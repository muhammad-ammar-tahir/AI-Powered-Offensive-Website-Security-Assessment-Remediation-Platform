import asyncio
import hashlib
import ipaddress
import uuid
from collections.abc import Awaitable, Callable
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import ScanArtifact
from app.services.scope_validation import (
    DNSResolver,
    _is_blocked_ip,
    _is_blocked_network,
    _is_private_ip,
    _is_private_network,
    default_dns_resolver,
)

HeadRequester = Callable[[str], Awaitable[tuple[int, str | None]]]


class EgressPolicyError(Exception):
    """Raised when pre-flight DNS, redirect, or scope checks block container launch."""


class ScopeTarget(BaseModel):
    project_url: str
    domains: list[str] = Field(default_factory=list)
    cidrs: list[str] = Field(default_factory=list)
    ports: list[int] = Field(default_factory=lambda: [80, 443])
    paths: list[str] = Field(default_factory=list)
    allow_private: bool = False


class EgressAllowlist(BaseModel):
    ips: list[str]
    cidrs: list[str]
    ports: list[int]
    paths: list[str]
    resolved_domains: dict[str, list[str]]


async def default_head_requester(url: str) -> tuple[int, str | None]:
    """Perform a single non-following HEAD request for redirect chain inspection."""
    async with httpx.AsyncClient(follow_redirects=False, timeout=10.0) as client:
        resp = await client.head(url)
        return resp.status_code, resp.headers.get("location")


def _domain_matches(hostname: str, allowed_domains: list[str]) -> bool:
    host = hostname.lower().rstrip(".")
    for pattern in allowed_domains:
        pat = pattern.strip().lower().rstrip(".")
        if not pat:
            continue
        if pat.startswith("*."):
            suffix = pat[1:]  # ".example.com"
            if host.endswith(suffix) and len(host) > len(suffix):
                return True
        elif host == pat:
            return True
    return False


def _ip_in_cidrs(ip_str: str, cidrs: list[str]) -> bool:
    ip_obj = ipaddress.ip_address(ip_str)
    for cidr in cidrs:
        net = ipaddress.ip_network(cidr, strict=False)
        if ip_obj in net:
            return True
    return False


class EgressEnforcer:
    """Pre-flight DNS/redirect verifier and nftables egress ruleset builder."""

    def __init__(
        self,
        resolver: DNSResolver | None = None,
        head_requester: HeadRequester | None = None,
    ) -> None:
        self._resolver = resolver or default_dns_resolver
        self._head_requester = head_requester or default_head_requester

    async def _resolve_and_check_host(
        self,
        hostname: str,
        *,
        allow_private: bool,
    ) -> list[str]:
        try:
            ips = await asyncio.to_thread(self._resolver, hostname)
        except OSError as exc:
            raise EgressPolicyError(f"DNS resolution failed for {hostname}: {exc}") from exc
        if not ips:
            raise EgressPolicyError(f"DNS returned no addresses for {hostname}")

        for ip_str in ips:
            ip_obj = ipaddress.ip_address(ip_str)
            if _is_blocked_ip(ip_obj):
                raise EgressPolicyError(
                    f"Host {hostname} resolved to blocked address {ip_str}"
                )
            if _is_private_ip(ip_obj) and not allow_private:
                raise EgressPolicyError(
                    f"Host {hostname} resolved to private address {ip_str} without allowance"
                )
        return ips

    async def resolve_and_validate(self, scope: ScopeTarget) -> EgressAllowlist:
        """Resolve scope to concrete IP/port allowlist, re-resolve DNS, and verify redirects."""
        # 1. Validate CIDRs
        valid_cidrs: list[str] = []
        for raw_cidr in scope.cidrs:
            cleaned = raw_cidr.strip()
            if not cleaned:
                continue
            try:
                net = ipaddress.ip_network(cleaned, strict=False)
            except ValueError as exc:
                raise EgressPolicyError(f"Invalid CIDR {cleaned}") from exc
            if _is_blocked_network(net):
                raise EgressPolicyError(f"Blocked loopback/link-local/metadata CIDR: {cleaned}")
            if _is_private_network(net) and not scope.allow_private:
                raise EgressPolicyError(f"Private CIDR {cleaned} not allowed")
            valid_cidrs.append(str(net))

        # 2. Validate ports
        valid_ports = sorted({p for p in scope.ports if 1 <= p <= 65535})
        if not valid_ports or len(valid_ports) != len(set(scope.ports)):
            raise EgressPolicyError("Scope must contain valid ports between 1 and 65535")

        # 3. Re-resolve DNS for all target domains
        parsed_root = urlparse(scope.project_url)
        target_domains = [d.strip() for d in scope.domains if d.strip()]
        if not target_domains and parsed_root.hostname:
            target_domains = [parsed_root.hostname]

        resolved_domains: dict[str, list[str]] = {}
        allowed_ips: list[str] = []
        for domain in target_domains:
            if domain.startswith("*."):
                # Wildcard pattern cannot be directly A-record resolved
                continue
            ips = await self._resolve_and_check_host(domain, allow_private=scope.allow_private)
            if valid_cidrs:
                for ip_str in ips:
                    if not _ip_in_cidrs(ip_str, valid_cidrs):
                        raise EgressPolicyError(
                            f"Resolved IP {ip_str} for {domain} falls outside declared CIDRs"
                        )
            resolved_domains[domain] = ips
            for ip_str in ips:
                if ip_str not in allowed_ips:
                    allowed_ips.append(ip_str)

        # 4. Pre-flight HEAD request redirect chain verification
        current_url = scope.project_url
        for _hop in range(10):
            parsed = urlparse(current_url)
            host = parsed.hostname
            if not host:
                raise EgressPolicyError(f"Invalid URL in redirect chain: {current_url}")

            # Verify host is in scope
            in_domain_scope = _domain_matches(host, target_domains)
            is_ip_literal = False
            try:
                ipaddress.ip_address(host)
                is_ip_literal = True
            except ValueError:
                is_ip_literal = False

            if is_ip_literal:
                ip_obj = ipaddress.ip_address(host)
                if _is_blocked_ip(ip_obj) or (_is_private_ip(ip_obj) and not scope.allow_private):
                    raise EgressPolicyError(f"Redirect target IP {host} is blocked")
                if not (_ip_in_cidrs(host, valid_cidrs) or host in allowed_ips):
                    raise EgressPolicyError(f"Redirect landed on out-of-scope IP {host}")
            else:
                if not in_domain_scope:
                    raise EgressPolicyError(
                        f"Redirect landed on out-of-scope host {host}"
                    )
                hop_ips = await self._resolve_and_check_host(
                    host, allow_private=scope.allow_private
                )
                if valid_cidrs and not all(_ip_in_cidrs(ip, valid_cidrs) for ip in hop_ips):
                    raise EgressPolicyError(
                        f"Redirect host {host} resolved outside declared CIDRs"
                    )
                for ip_str in hop_ips:
                    if ip_str not in allowed_ips:
                        allowed_ips.append(ip_str)

            try:
                status_code, location = await self._head_requester(current_url)
            except Exception as exc:
                raise EgressPolicyError(
                    f"Pre-flight HEAD request failed for {current_url}: {exc}"
                ) from exc

            if status_code in {301, 302, 303, 307, 308} and location:
                current_url = urljoin(current_url, location)
                continue
            break

        if not allowed_ips and not valid_cidrs:
            raise EgressPolicyError("Resolved allowlist is empty")

        return EgressAllowlist(
            ips=allowed_ips,
            cidrs=valid_cidrs,
            ports=valid_ports,
            paths=scope.paths,
            resolved_domains=resolved_domains,
        )


def generate_nftables_ruleset(
    job_id: str,
    allowlist: EgressAllowlist,
    *,
    bridge_name: str = "br-scanner-egress",
    allow_private: bool = False,
) -> str:
    """Compute a per-scan nftables ruleset allowing ONLY allowlisted IPs/CIDRs and ports."""
    safe_id = "".join(ch for ch in job_id if ch.isalnum())[:16] or "scan"
    table_name = f"scanner_egress_{safe_id}"
    ports_expr = ", ".join(str(p) for p in allowlist.ports)

    lines = [
        f"table inet {table_name} {{",
        "    chain forward {",
        "        type filter hook forward priority 0; policy accept;",
        f'        iifname "{bridge_name}" jump scanner_egress_rules',
        "    }",
        "    chain scanner_egress_rules {",
        "        ct state established,related accept",
        "        ip daddr 127.0.0.0/8 drop",
        "        ip daddr 169.254.0.0/16 drop",
        "        ip6 daddr ::1/128 drop",
        "        ip6 daddr fe80::/10 drop",
    ]
    if not allow_private:
        lines.extend(
            [
                "        ip daddr 10.0.0.0/8 drop",
                "        ip daddr 172.16.0.0/12 drop",
                "        ip daddr 192.168.0.0/16 drop",
                "        ip6 daddr fc00::/7 drop",
            ]
        )

    for ip_str in allowlist.ips:
        ip_obj = ipaddress.ip_address(ip_str)
        family = "ip" if ip_obj.version == 4 else "ip6"
        lines.append(f"        {family} daddr {ip_str} tcp dport {{ {ports_expr} }} accept")

    for cidr_str in allowlist.cidrs:
        net = ipaddress.ip_network(cidr_str, strict=False)
        family = "ip" if net.version == 4 else "ip6"
        lines.append(f"        {family} daddr {cidr_str} tcp dport {{ {ports_expr} }} accept")

    lines.extend(
        [
            '        log prefix "SCANNER_EGRESS_DROP " drop',
            "    }",
            "}",
        ]
    )
    return "\n".join(lines) + "\n"


def ruleset_sha256(ruleset: str) -> str:
    """Compute SHA-256 digest of the effective nftables ruleset."""
    return hashlib.sha256(ruleset.encode("utf-8")).hexdigest()


async def record_egress_ruleset_artifact(
    db: AsyncSession,
    job_id: uuid.UUID,
    ruleset: str,
) -> ScanArtifact:
    """Persist the effective egress ruleset hash in scan_artifacts for auditability."""
    artifact = ScanArtifact(
        job_id=job_id,
        kind="egress_ruleset",
        path=f"nftables/scan-{job_id}.nft",
        hash=ruleset_sha256(ruleset),
    )
    db.add(artifact)
    await db.flush()
    return artifact


class FirewallClient:
    """Internal HTTP client used ONLY by the supervisor to apply/remove per-scan nftables rules."""

    def __init__(self, firewall_url: str | None = None) -> None:
        self._base_url = (firewall_url or get_settings().FIREWALL_URL).rstrip("/")

    async def apply_rules(self, job_id: str, ruleset: str) -> dict[str, str]:
        async with httpx.AsyncClient(base_url=self._base_url, timeout=10.0) as client:
            resp = await client.post("/rules", json={"job_id": job_id, "ruleset": ruleset})
            resp.raise_for_status()
            data: dict[str, str] = resp.json()
            return data

    async def delete_rules(self, job_id: str) -> dict[str, str]:
        async with httpx.AsyncClient(base_url=self._base_url, timeout=10.0) as client:
            resp = await client.delete(f"/rules/{job_id}")
            resp.raise_for_status()
            data: dict[str, str] = resp.json()
            return data


import hashlib
import hmac
import ipaddress
import re
import uuid
from collections.abc import Awaitable, Callable
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import ScanArtifact
from app.security.scope_policy import (
    DNSResolver,
    _is_blocked_ip,
    _is_blocked_network,
    _is_private_ip,
    _is_private_network,
    checked_http_url,
    default_dns_resolver,
    ip_in_cidrs,
    resolve_targets,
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
    pinned_ips: dict[str, str] = Field(default_factory=dict)


def job_network_name(job_id: str) -> str:
    """Return isolated per-job Docker bridge network name."""
    safe_id = "".join(ch for ch in job_id if ch.isalnum())[:12] or "scan"
    return f"scanner-egress-{safe_id}"


def job_bridge_name(job_id: str) -> str:
    """Return Linux bridge interface name <= 15 chars (IFNAMSIZ) for a scan job."""
    safe_id = "".join(ch for ch in job_id if ch.isalnum())[:12] or "scan"
    return f"br-{safe_id}"


async def default_head_requester(
    url: str,
    pinned_ip: str | None = None,
) -> tuple[int, str | None]:
    """Perform a non-following HEAD request, pinning the resolved IP to prevent DNS rebinding."""
    if EgressEnforcer.has_network_coverage() is not True:
        raise EgressPolicyError("Live HEAD unavailable without URL policy coverage")
    parsed = urlparse(url)
    request_url = url
    headers: dict[str, str] = {}
    extensions: dict[str, object] = {}

    if pinned_ip and parsed.hostname:
        ip_obj = ipaddress.ip_address(pinned_ip)
        host_literal = f"[{pinned_ip}]" if ip_obj.version == 6 else pinned_ip
        netloc = f"{host_literal}:{parsed.port}" if parsed.port else host_literal
        request_url = parsed._replace(netloc=netloc).geturl()
        host_header = f"{parsed.hostname}:{parsed.port}" if parsed.port else parsed.hostname
        headers["Host"] = host_header
        if parsed.scheme == "https":
            extensions["sni_hostname"] = parsed.hostname

    async with httpx.AsyncClient(follow_redirects=False, timeout=10.0) as client:
        resp = await client.head(
            request_url,
            headers=headers or None,
            extensions=extensions or None,
        )
        return resp.status_code, resp.headers.get("location")


class EgressEnforcer:
    """Pre-flight DNS/redirect verifier and nftables egress ruleset builder."""

    def __init__(
        self,
        resolver: DNSResolver | None = None,
        head_requester: HeadRequester | None = None,
    ) -> None:
        self._resolver = resolver or default_dns_resolver
        self._head_requester = head_requester or default_head_requester

    @staticmethod
    def has_network_coverage() -> bool:
        # No mandatory L7 enforcement point or persisted approval-time address
        # pins exist. An IP/port firewall cannot prove a URL restriction.
        return False

    async def _resolve_and_check_host(
        self,
        hostname: str,
        *,
        allow_private: bool,
    ) -> list[str]:
        try:
            ips = await resolve_targets(hostname, self._resolver)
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
        if self._resolver is default_dns_resolver or self._head_requester is default_head_requester:
            raise EgressPolicyError("Live preflight unavailable without URL policy coverage")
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
        try:
            parsed_root = checked_http_url(scope.project_url, valid_ports, scope.paths)
        except ValueError as exc:
            raise EgressPolicyError("Invalid or out-of-scope project URL") from exc
        target_domains = [d.strip() for d in scope.domains if d.strip()]

        target_domains = [domain.lower().rstrip(".") for domain in target_domains]
        if parsed_root.hostname not in target_domains or any("*" in d for d in target_domains):
            raise EgressPolicyError("Explicit approved host required")
        resolved_domains: dict[str, list[str]] = {}
        pinned_ips: dict[str, str] = {}
        allowed_ips: list[str] = []
        for domain in target_domains:
            ips = await self._resolve_and_check_host(domain, allow_private=scope.allow_private)
            if valid_cidrs:
                for ip_str in ips:
                    if not ip_in_cidrs(ip_str, valid_cidrs):
                        raise EgressPolicyError(
                            f"Resolved IP {ip_str} for {domain} falls outside declared CIDRs"
                        )
            resolved_domains[domain] = ips
            pinned_ips[domain.lower()] = ips[0]
            for ip_str in ips:
                if ip_str not in allowed_ips:
                    allowed_ips.append(ip_str)

        # Offline evaluation only. Never treat a redirect as permission to add a pin.
        current_url = scope.project_url
        for _hop in range(10):
            try:
                parsed = checked_http_url(current_url, valid_ports, scope.paths)
            except ValueError as exc:
                raise EgressPolicyError("Redirect blocked: invalid or out-of-scope URL") from exc
            host = parsed.hostname or ""
            if parsed.scheme != parsed_root.scheme:
                raise EgressPolicyError("Scheme changed")
            if host not in pinned_ips:
                raise EgressPolicyError("Redirect blocked: out-of-scope host")
            answers = await self._resolve_and_check_host(host, allow_private=scope.allow_private)
            if set(answers) != set(resolved_domains[host]):
                raise EgressPolicyError("Address changed")
            try:
                status_code, location = await self._head_requester(current_url)
            except Exception as exc:
                raise EgressPolicyError("Policy response unavailable") from exc
            if 300 <= status_code < 400:
                if status_code not in {301, 302, 303, 307, 308} or not location:
                    raise EgressPolicyError("Unsupported redirect")
                try:
                    current_url = urljoin(current_url, location)
                except ValueError as exc:
                    raise EgressPolicyError("Invalid redirect") from exc
                continue
            if not 200 <= status_code < 300:
                raise EgressPolicyError("Policy response unavailable")
            break
        else:
            raise EgressPolicyError("Redirect limit exceeded")

        if not allowed_ips and not valid_cidrs:
            raise EgressPolicyError("Resolved allowlist is empty")

        return EgressAllowlist(
            ips=allowed_ips,
            cidrs=valid_cidrs,
            ports=valid_ports,
            paths=scope.paths,
            resolved_domains=resolved_domains,
            pinned_ips=pinned_ips,
        )


def generate_nftables_ruleset(
    job_id: str,
    allowlist: EgressAllowlist,
    *,
    bridge_name: str | None = None,
    allow_private: bool = False,
    proxy_endpoint: tuple[str, int] | None = None,
) -> str:
    """Compute a per-scan nftables ruleset keyed to the job's isolated bridge."""
    safe_id = "".join(ch for ch in job_id if ch.isalnum())[:16] or "scan"
    table_name = f"scanner_egress_{safe_id}"
    resolved_bridge = bridge_name or job_bridge_name(job_id)
    ports_expr = ", ".join(str(p) for p in allowlist.ports)

    lines = [
        f"table inet {table_name} {{",
        "    chain forward {",
        "        type filter hook forward priority 0; policy accept;",
        f'        iifname "{resolved_bridge}" jump scanner_egress_rules',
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

    if proxy_endpoint is not None:
        proxy_ip, proxy_port = proxy_endpoint
        ip_obj = ipaddress.ip_address(proxy_ip)
        family = "ip" if ip_obj.version == 4 else "ip6"
        lines.append(f"        {family} daddr {proxy_ip} tcp dport {proxy_port} accept")
    else:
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
    """Job-bound absence checks only. No public rule installation protocol."""

    def __init__(
        self,
        firewall_url: str | None = None,
        service_token: str | None = None,
    ) -> None:
        settings = get_settings()
        self._base_url = (
            settings.FIREWALL_URL if firewall_url is None else firewall_url
        ).rstrip("/")
        self._secret = settings.FIREWALL_AUTH_SECRET if service_token is None else service_token
        if self._secret and self._secret in {settings.SERVICE_AUTH_SECRET, settings.APP_SECRET_KEY}:
            raise EgressPolicyError("Independent firewall credential required")

    async def apply_rules(self, job_id: str) -> dict[str, str]:
        raise EgressPolicyError("Rule installation is unavailable")

    async def verify_absence(self, job_id: str) -> dict[str, str]:
        key = uuid.UUID(job_id)
        if str(key) != job_id or not key.int:
            raise EgressPolicyError("Invalid job identity")
        if not self._base_url or not re.fullmatch(r"[0-9a-f]{64}", self._secret):
            raise EgressPolicyError("Firewall verification unavailable")
        token = hmac.digest(
            bytes.fromhex(self._secret), b"rules-absence:v1:" + key.bytes, "sha256",
        ).hex()
        async with httpx.AsyncClient(
            base_url=self._base_url, timeout=6.0, trust_env=False,
        ) as client:
            resp = await client.get(
                f"/jobs/{job_id}/rules/absence", headers={"X-Service-Token": token},
            )
            resp.raise_for_status()
            data: dict[str, str] = resp.json()
            return data

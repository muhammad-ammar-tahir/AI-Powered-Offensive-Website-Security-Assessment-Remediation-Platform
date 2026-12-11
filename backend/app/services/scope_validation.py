import asyncio
import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlparse

from app.schemas.projects import ScopeCheckResult, ScopeValidationResponse

BLOCKED_IPV4_NETS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("224.0.0.0/4"),
)

BLOCKED_IPV6_NETS = (
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("::/128"),
    ipaddress.ip_network("ff00::/8"),
)

PRIVATE_IPV4_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)

PRIVATE_IPV6_NETS = (ipaddress.ip_network("fc00::/7"),)

DNSResolver = Callable[[str], list[str]]


def default_dns_resolver(hostname: str) -> list[str]:
    """Resolve hostname to unique IP strings using system DNS."""
    infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        ip_str = str(sockaddr[0])
        if ip_str not in ips:
            ips.append(ip_str)
    return ips


def _is_blocked_network(net: ipaddress.IPv4Network | ipaddress.IPv6Network) -> bool:
    if isinstance(net, ipaddress.IPv4Network):
        return any(net.overlaps(blocked) for blocked in BLOCKED_IPV4_NETS)
    return any(net.overlaps(blocked) for blocked in BLOCKED_IPV6_NETS)


def _is_private_network(net: ipaddress.IPv4Network | ipaddress.IPv6Network) -> bool:
    if isinstance(net, ipaddress.IPv4Network):
        return any(net.overlaps(priv) for priv in PRIVATE_IPV4_NETS)
    return any(net.overlaps(priv) for priv in PRIVATE_IPV6_NETS)


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv4Address):
        return any(ip_obj in blocked for blocked in BLOCKED_IPV4_NETS)
    return any(ip_obj in blocked for blocked in BLOCKED_IPV6_NETS)


def _is_private_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv4Address):
        return any(ip_obj in priv for priv in PRIVATE_IPV4_NETS)
    return any(ip_obj in priv for priv in PRIVATE_IPV6_NETS)


class ScopeValidationService:
    """Server-authoritative scope validation (DNS resolution, reserved/private range checks)."""

    def __init__(self, resolver: DNSResolver | None = None) -> None:
        self._resolver = resolver or default_dns_resolver

    async def validate(
        self,
        *,
        project_url: str,
        domains: list[str],
        cidrs: list[str],
        ports: list[int],
        allow_private: bool = False,
    ) -> ScopeValidationResponse:
        errors: list[str] = []
        checks: list[ScopeCheckResult] = []

        # 1. Determine target hostnames
        target_domains = [d.strip() for d in domains if d.strip()]
        if not target_domains:
            parsed = urlparse(project_url)
            if parsed.hostname:
                target_domains = [parsed.hostname]

        # 2. Validate CIDRs for syntax, blocked ranges, and private ranges
        blocked_cidr_hits: list[str] = []
        private_cidr_hits: list[str] = []
        invalid_cidrs: list[str] = []

        for raw_cidr in cidrs:
            cleaned = raw_cidr.strip()
            if not cleaned:
                continue
            try:
                net = ipaddress.ip_network(cleaned, strict=False)
            except ValueError:
                invalid_cidrs.append(cleaned)
                continue

            if _is_blocked_network(net):
                blocked_cidr_hits.append(cleaned)
            elif _is_private_network(net) and not allow_private:
                private_cidr_hits.append(cleaned)

        if invalid_cidrs:
            errors.append(f"Invalid CIDR syntax: {', '.join(invalid_cidrs)}")
        if blocked_cidr_hits:
            joined = ", ".join(blocked_cidr_hits)
            errors.append(
                f"Blocked loopback/link-local/metadata/multicast CIDRs: {joined}"
            )
        if private_cidr_hits:
            errors.append(
                f"Private CIDRs require explicit allowance: {', '.join(private_cidr_hits)}"
            )

        checks.append(
            ScopeCheckResult(
                name="blocked_destinations",
                passed=not blocked_cidr_hits and not invalid_cidrs,
                detail=(
                    "No loopback, link-local, metadata, or malformed CIDRs"
                    if not blocked_cidr_hits and not invalid_cidrs
                    else "Contains blocked or invalid CIDRs"
                ),
            )
        )
        checks.append(
            ScopeCheckResult(
                name="private_ranges",
                passed=not private_cidr_hits,
                detail=(
                    "Private range policy satisfied"
                    if not private_cidr_hits
                    else "Private CIDR overlap detected without explicit allowance"
                ),
            )
        )

        # 3. Validate ports
        invalid_ports = [p for p in ports if p < 1 or p > 65535]
        if invalid_ports:
            errors.append(f"Invalid port numbers: {invalid_ports}")

        # 4. DNS resolution check for domains
        dns_failures: list[str] = []
        dns_blocked_ips: list[str] = []
        dns_private_ips: list[str] = []

        if not target_domains and not cidrs:
            dns_failures.append("No target domain or CIDR specified")

        for domain in target_domains:
            try:
                resolved_ips = await asyncio.to_thread(self._resolver, domain)
            except OSError:
                dns_failures.append(domain)
                continue

            if not resolved_ips:
                dns_failures.append(domain)
                continue

            for ip_str in resolved_ips:
                ip_obj = ipaddress.ip_address(ip_str)
                if _is_blocked_ip(ip_obj):
                    dns_blocked_ips.append(f"{domain}->{ip_str}")
                elif _is_private_ip(ip_obj) and not allow_private:
                    dns_private_ips.append(f"{domain}->{ip_str}")

        if dns_failures:
            errors.append(f"DNS resolution failed for: {', '.join(dns_failures)}")
        if dns_blocked_ips:
            joined = ", ".join(dns_blocked_ips)
            errors.append(
                f"Domain resolves to blocked loopback/link-local/metadata IP: {joined}"
            )
        if dns_private_ips:
            joined = ", ".join(dns_private_ips)
            errors.append(
                f"Domain resolves to private IP without explicit allowance: {joined}"
            )

        checks.append(
            ScopeCheckResult(
                name="dns_resolves",
                passed=not dns_failures and not dns_blocked_ips and not dns_private_ips,
                detail=(
                    "All target domains resolved to allowed addresses"
                    if not dns_failures and not dns_blocked_ips and not dns_private_ips
                    else "DNS resolution failed or resolved to disallowed address"
                ),
            )
        )

        return ScopeValidationResponse(
            valid=len(errors) == 0,
            checks=checks,
            errors=errors,
        )

"""Canonical scope policy primitives shared across lifecycle stages.

Both pre-approval scope validation (`app.services.scope_validation`) and execution-time
egress enforcement (`app.services.egress_enforcer` / `app.services.egress_proxy`) import
IP classification, DNS resolution, and target validation from this module.
Lifecycle-stage differences (advisory check summaries at registration vs fail-closed
nftables/proxy allowlisting at scan execution) remain in their respective services.
"""

import asyncio
import ipaddress
from collections.abc import Callable
from typing import Literal
from urllib.parse import SplitResult, urlsplit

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
IPClassification = Literal["blocked", "private", "public"]


def default_dns_resolver(hostname: str) -> list[str]:
    """No authorized system resolver is configured for target lookups."""
    raise OSError("Live DNS policy unavailable")


def classify_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> IPClassification:
    """Classify an IP address as 'blocked', 'private', or 'public'."""
    is_v4 = isinstance(ip_obj, ipaddress.IPv4Address)
    blocked_nets = BLOCKED_IPV4_NETS if is_v4 else BLOCKED_IPV6_NETS
    if any(ip_obj in blocked for blocked in blocked_nets):
        return "blocked"
    private_nets = PRIVATE_IPV4_NETS if is_v4 else PRIVATE_IPV6_NETS
    if any(ip_obj in priv for priv in private_nets):
        return "private"
    return "public"


def classify_network(
    net: ipaddress.IPv4Network | ipaddress.IPv6Network,
) -> IPClassification:
    """Classify a CIDR network as 'blocked', 'private', or 'public'."""
    is_v4 = isinstance(net, ipaddress.IPv4Network)
    blocked_nets = BLOCKED_IPV4_NETS if is_v4 else BLOCKED_IPV6_NETS
    if any(net.overlaps(blocked) for blocked in blocked_nets):
        return "blocked"
    private_nets = PRIVATE_IPV4_NETS if is_v4 else PRIVATE_IPV6_NETS
    if any(net.overlaps(priv) for priv in private_nets):
        return "private"
    return "public"


def _is_blocked_network(net: ipaddress.IPv4Network | ipaddress.IPv6Network) -> bool:
    return classify_network(net) == "blocked"


def _is_private_network(net: ipaddress.IPv4Network | ipaddress.IPv6Network) -> bool:
    return classify_network(net) == "private"


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return classify_ip(ip_obj) == "blocked"


def _is_private_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return classify_ip(ip_obj) == "private"


async def resolve_targets(
    hostname: str,
    resolver: DNSResolver | None = None,
) -> list[str]:
    """Resolve a target hostname asynchronously using the configured DNS resolver."""
    fn = resolver or default_dns_resolver
    return await asyncio.to_thread(fn, hostname)


def domain_matches(hostname: str, allowed_domains: list[str]) -> bool:
    """Check whether hostname matches any exact or wildcard domain pattern."""
    host = hostname.lower().rstrip(".")
    for pattern in allowed_domains:
        pat = pattern.strip().lower().rstrip(".")
        if not pat:
            continue
        if pat.startswith("*."):
            suffix = pat[1:]
            if host.endswith(suffix) and len(host) > len(suffix):
                return True
        elif host == pat:
            return True
    return False


def ip_in_cidrs(ip_str: str, cidrs: list[str]) -> bool:
    """Check whether an IP string belongs to any CIDR in the allowlist."""
    ip_obj = ipaddress.ip_address(ip_str)
    for cidr in cidrs:
        net = ipaddress.ip_network(cidr, strict=False)
        if ip_obj in net:
            return True
    return False


def checked_http_url(url: str, ports: list[int], paths: list[str]) -> SplitResult:
    """Reject ambiguous targets before host lookup or redirect evaluation."""
    if any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ValueError("Invalid URL")
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"} or not parsed.hostname
        or parsed.username is not None or parsed.netloc.endswith(":")
        or "%" in parsed.netloc or parsed.fragment
    ):
        raise ValueError("Unsupported URL")
    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    if port == 0 or port not in ports:
        raise ValueError("Port outside scope")
    if not path_matches(parsed.path or "/", paths):
        raise ValueError("Path outside scope")
    return parsed


def path_matches(request_path: str, allowed_paths: list[str]) -> bool:
    """Check whether request_path matches any configured path prefix."""
    if (
        not request_path.startswith("/") or any(c in request_path for c in ("%", ";", "//", "\\"))
        or any(segment in {".", ".."} for segment in request_path.split("/"))
    ):
        return False
    if not allowed_paths:
        return True
    normalized_req = request_path or "/"
    for raw_prefix in allowed_paths:
        prefix = raw_prefix.strip()
        if not prefix:
            continue
        if prefix == "/":
            return True
        clean = prefix.rstrip("/")
        if normalized_req == clean or normalized_req.startswith(f"{clean}/"):
            return True
    return False


def validate_target(
    host: str,
    port: int,
    path: str,
    *,
    allowed_domains: list[str],
    allowed_cidrs: list[str],
    allowed_ports: list[int],
    allowed_paths: list[str],
    allow_private: bool = False,
) -> tuple[bool, str]:
    """Validate a concrete (host, port, path) tuple against approved scope policy."""
    if port not in allowed_ports:
        return False, f"Port {port} not in allowed_ports"

    clean_host = host.strip().lower().rstrip(".")
    if not clean_host:
        return False, "Missing target host"

    try:
        ip_obj = ipaddress.ip_address(clean_host)
        cls = classify_ip(ip_obj)
        if cls == "blocked":
            return False, f"Target IP {clean_host} is blocked"
        if cls == "private" and not allow_private:
            return False, f"Private target IP {clean_host} not allowed"
        if not domain_matches(clean_host, allowed_domains) and not ip_in_cidrs(
            clean_host, allowed_cidrs
        ):
            return False, f"Target IP {clean_host} not in allowed_cidrs"
    except ValueError:
        if not domain_matches(clean_host, allowed_domains):
            return False, f"Host {clean_host} not in allowed_domains"

    if not path_matches(path, allowed_paths):
        return False, f"Path {path} not in allowed_paths"

    return True, "allowed"

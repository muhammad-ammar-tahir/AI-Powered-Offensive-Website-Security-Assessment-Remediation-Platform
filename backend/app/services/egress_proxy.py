import asyncio
import contextlib
import ipaddress
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import BaseModel, Field

from app.security.scope_policy import domain_matches, path_matches


class EgressProxyPolicy(BaseModel):
    """L7 egress policy enforced by the per-scan forward proxy."""

    allowed_hosts: list[str] = Field(default_factory=list)
    pinned_ips: dict[str, str] = Field(default_factory=dict)
    allowed_ports: list[int] = Field(default_factory=lambda: [80, 443])
    allowed_paths: list[str] = Field(default_factory=list)
    allowed_methods: list[str] = Field(
        default_factory=lambda: ["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"]
    )


class L7EgressProxy:
    """Per-scan L7 HTTP forward proxy enforcing method, host, port, path, and pinned-IP DNS."""

    def __init__(
        self,
        policy: EgressProxyPolicy,
        *,
        bind_host: str = "127.0.0.1",
        bind_port: int = 0,
    ) -> None:
        self.policy = policy
        self._bind_host = bind_host
        self._bind_port = bind_port
        self._server: asyncio.Server | None = None
        self.port: int = bind_port

    def check_request(self, method: str, target_url: str) -> tuple[bool, str, str | None]:
        """Validate method, host, port, path, and resolve pinned IP without DNS lookup."""
        upper_method = method.upper()
        if upper_method not in {m.upper() for m in self.policy.allowed_methods}:
            return False, f"Method {upper_method} not allowed", None

        parsed = urlparse(target_url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if not host:
            return False, "Missing target host", None

        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if port not in self.policy.allowed_ports:
            return False, f"Port {port} not in allowed_ports", None

        pinned_ip = self.policy.pinned_ips.get(host)
        host_allowed = domain_matches(host, self.policy.allowed_hosts)
        if not host_allowed:
            try:
                ipaddress.ip_address(host)
                if host in self.policy.pinned_ips.values():
                    host_allowed = True
                    pinned_ip = host
            except ValueError:
                host_allowed = False

        if not host_allowed:
            return False, f"Host {host} not in allowed_hosts", None

        if pinned_ip is None:
            return False, f"No pinned IP for host {host} (DNS rebinding guard)", None

        req_path = parsed.path or "/"
        if not path_matches(req_path, self.policy.allowed_paths):
            return False, f"Path {req_path} not in allowed_paths", None

        return True, "allowed", pinned_ip

    async def _send_forbidden(self, writer: asyncio.StreamWriter, reason: str) -> None:
        body = f"Blocked by L7 egress policy: {reason}\n".encode()
        response = (
            b"HTTP/1.1 403 Forbidden\r\n"
            b"Content-Type: text/plain\r\n"
            + f"Content-Length: {len(body)}\r\n".encode("ascii")
            + b"Connection: close\r\n\r\n"
            + body
        )
        writer.write(response)
        await writer.drain()

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            raw_line = await asyncio.wait_for(reader.readline(), timeout=10.0)
            if not raw_line:
                return
            request_line = raw_line.decode("latin-1").strip()
            parts = request_line.split(" ", 2)
            if len(parts) != 3:
                await self._send_forbidden(writer, "Malformed HTTP request line")
                return

            method, raw_target, _version = parts
            headers: dict[str, str] = {}
            while True:
                hline = await asyncio.wait_for(reader.readline(), timeout=10.0)
                if not hline or hline in (b"\r\n", b"\n"):
                    break
                decoded = hline.decode("latin-1").strip()
                if ":" in decoded:
                    k, v = decoded.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            content_length = int(headers.get("content-length", "0") or "0")
            body_bytes = b""
            if content_length > 0:
                body_bytes = await asyncio.wait_for(
                    reader.readexactly(content_length), timeout=10.0
                )

            if method.upper() == "CONNECT":
                await self._send_forbidden(
                    writer, "CONNECT tunnel disabled for L7 path enforcement"
                )
                return

            allowed, reason, pinned_ip = self.check_request(method, raw_target)
            if not allowed or pinned_ip is None:
                await self._send_forbidden(writer, reason)
                return

            parsed = urlparse(raw_target)
            ip_obj = ipaddress.ip_address(pinned_ip)
            host_literal = f"[{pinned_ip}]" if ip_obj.version == 6 else pinned_ip
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            pinned_url = parsed._replace(netloc=f"{host_literal}:{port}").geturl()

            forward_headers = {
                k: v
                for k, v in headers.items()
                if k not in {"proxy-connection", "connection", "host", "content-length"}
            }
            assert parsed.hostname is not None
            forward_headers["host"] = (
                f"{parsed.hostname}:{parsed.port}" if parsed.port else parsed.hostname
            )
            extensions: dict[str, object] = {}
            if parsed.scheme == "https":
                extensions["sni_hostname"] = parsed.hostname

            async with httpx.AsyncClient(follow_redirects=False, timeout=15.0) as client:
                upstream = await client.request(
                    method=method.upper(),
                    url=pinned_url,
                    headers=forward_headers,
                    content=body_bytes if body_bytes else None,
                    extensions=extensions or None,
                )

            if upstream.status_code in {301, 302, 303, 307, 308}:
                loc = upstream.headers.get("location")
                if loc:
                    redir_url = urljoin(raw_target, loc)
                    redir_ok, redir_reason, _ = self.check_request("GET", redir_url)
                    if not redir_ok:
                        await self._send_forbidden(
                            writer, f"Redirect blocked: {redir_reason}"
                        )
                        return

            resp_body = upstream.content
            status_line = f"HTTP/1.1 {upstream.status_code} {upstream.reason_phrase}\r\n".encode(
                "latin-1"
            )
            resp_headers = [
                f"Content-Length: {len(resp_body)}\r\n".encode("ascii"),
                b"Connection: close\r\n",
            ]
            content_type = upstream.headers.get("content-type")
            if content_type:
                resp_headers.append(f"Content-Type: {content_type}\r\n".encode("latin-1"))
            writer.write(status_line + b"".join(resp_headers) + b"\r\n" + resp_body)
            await writer.drain()
        except Exception as exc:
            with contextlib.suppress(Exception):
                await self._send_forbidden(writer, f"Proxy error: {type(exc).__name__}")
        finally:
            with contextlib.suppress(Exception):
                writer.close()
                await writer.wait_closed()

    async def start(self) -> int:
        self._server = await asyncio.start_server(
            self._handle_client,
            self._bind_host,
            self._bind_port,
        )
        sockets = self._server.sockets
        if sockets:
            self.port = int(sockets[0].getsockname()[1])
        return self.port

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

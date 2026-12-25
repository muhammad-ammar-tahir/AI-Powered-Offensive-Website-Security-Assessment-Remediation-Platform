"""Inert inventory projections. Never resolve a name or follow a document URL."""

import hashlib
import re
from collections.abc import Iterator
from ipaddress import ip_address
from typing import Literal, Never
from urllib.parse import urlsplit
from uuid import UUID
from xml.etree.ElementTree import Element, TreeBuilder
from xml.parsers import expat

from app.services.report_import import (
    MAX_OBSERVATIONS,
    ImportPreview,
    InvalidReport,
    InventoryObservation,
    InventoryService,
    Provenance,
    decode_json,
    validate_input,
)

type Record = tuple[str, list[str], list[InventoryService]]
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
# A closed grammar bounds nesting and excludes scripts, references and command arguments.
_XML = {
    "nmaprun": ({"host"}, {"scanner", "xmloutputversion", "version", "start"}),
    "host": ({"address", "hostnames", "ports", "status"}, {"starttime", "endtime"}),
    "status": (set(), {"state", "reason", "reason_ttl"}),
    "address": (set(), {"addr", "addrtype"}),
    "hostnames": ({"hostname"}, set()),
    "hostname": (set(), {"name", "type"}),
    "ports": ({"port"}, set()),
    "port": ({"state", "service"}, {"protocol", "portid"}),
    "state": (set(), {"state", "reason", "reason_ttl"}),
    "service": (set(), {"name", "method", "conf"}),
}


def _reject(*args: object) -> Never:
    raise InvalidReport("Unsupported inventory data")


def _host(value: str) -> str:
    if not value.isascii() or "%" in value:
        _reject()
    name = value.lower().removesuffix(".")
    try:
        return str(ip_address(name))
    except ValueError:
        if len(name) > 253 or not all(_LABEL.fullmatch(part) for part in name.split(".")):
            _reject()
        return name


def _port(value: object) -> int:
    if isinstance(value, str) and re.fullmatch("[0-9]{1,5}", value):
        value = int(value)
    if type(value) is not int or not 1 <= value <= 65535:
        _reject()
    return value


def _xml(document: bytes) -> Element:
    tree = TreeBuilder()
    stack: list[str] = []
    counts: dict[str, int] = {}

    def start(tag: str, attrs: dict[str, str]) -> None:
        if tag not in (_XML[stack[-1]][0] if stack else {"nmaprun"}):
            _reject()
        counts[tag] = counts.get(tag, 0) + 1
        if counts[tag] > MAX_OBSERVATIONS or not attrs.keys() <= _XML[tag][1]:
            _reject()
        stack.append(tag)
        tree.start(tag, attrs)

    def end(tag: str) -> None:
        stack.pop()
        tree.end(tag)

    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.StartDoctypeDeclHandler = _reject
    parser.EntityDeclHandler = _reject
    parser.ExternalEntityRefHandler = _reject
    parser.ProcessingInstructionHandler = _reject
    parser.StartCdataSectionHandler = _reject
    parser.CharacterDataHandler = lambda text: _reject() if text.strip() else None
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    try:
        parser.Parse(document.decode("utf-8"), True)
    except expat.ExpatError, UnicodeError:
        raise InvalidReport("Malformed inventory XML") from None
    return tree.close()


def _nmap(document: bytes) -> Iterator[Record]:
    root = _xml(document)
    if root.get("scanner") != "nmap" or root.get("xmloutputversion") != "1.05":
        _reject()
    for host in root:
        addresses = host.findall("address")
        if len(addresses) != 1:
            _reject()
        addr = addresses[0]
        try:
            ip = ip_address(addr.get("addr", ""))
        except ValueError:
            raise InvalidReport("Invalid inventory address") from None
        if "%" in str(ip) or addr.get("addrtype") != f"ipv{ip.version}":
            _reject()
        labels = [_host(n.get("name", "")) for n in host.findall("hostnames/hostname")]
        services = []
        for port in host.findall("ports/port"):
            protocol = port.get("protocol")
            states = port.findall("state")
            if (
                protocol not in ("tcp", "udp")
                or len(states) != 1
                or len(port.findall("service")) > 1
            ):
                _reject()
            number = _port(port.get("portid"))
            state = states[0].get("state")
            if state in ("closed", "filtered"):
                continue
            if state != "open":
                _reject()
            service = port.find("service")
            name = service.get("name") if service is not None else None
            if name is not None and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.+_-]{0,62}", name):
                _reject()
            services.append(InventoryService(protocol, number, name))
        yield str(ip), labels, services


def _httpx(document: bytes) -> Iterator[Record]:
    for line in document.splitlines():
        row = decode_json(line)
        if not isinstance(row, dict) or row.keys() - {"url", "scheme", "port", "status_code"}:
            _reject()
        url, code = row.get("url"), row.get("status_code")
        if type(code) is not int or not 100 <= code <= 599:
            _reject()
        if not isinstance(url, str) or not re.fullmatch(r"https?://[a-zA-Z0-9.\[\]:-]+/?", url):
            _reject()
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            raise InvalidReport("Invalid inventory authority") from None
        name = _host(parts.hostname or "")
        port = _port(port if port is not None else (443 if parts.scheme == "https" else 80))
        authority = f"[{parts.hostname}]" if ":" in name else parts.hostname
        if parts.netloc.lower() not in {authority, f"{authority}:{port}"}:
            _reject()
        if row.get("scheme", parts.scheme) != parts.scheme or _port(row.get("port", port)) != port:
            _reject()
        yield name, [], [InventoryService("tcp", port, parts.scheme, code)]


def parse_inventory(
    document: bytes,
    *,
    source: Literal["nmap_xml", "httpx_jsonl"],
    project_id: UUID,
    actor_id: UUID,
    project_url: str,
) -> ImportPreview:
    validate_input(document, project_id, actor_id)
    try:
        project = urlsplit(project_url)
        if not project_id.int or project.scheme not in {"http", "https"}:
            _reject()
        chosen = _host(project.hostname or "")
    except ValueError:
        raise InvalidReport("Unknown project identity") from None
    if source not in ("nmap_xml", "httpx_jsonl"):
        _reject()
    records = _nmap(document) if source == "nmap_xml" else _httpx(document)
    assets: dict[str, InventoryObservation] = {}
    warnings = []
    for index, (asset, labels, services) in enumerate(records):
        if index >= MAX_OBSERVATIONS:
            _reject()
        previous = assets.get(asset)
        indices: tuple[int, ...] = (index,)
        review = chosen not in {asset, *labels} or any(label != chosen for label in labels)
        if previous:
            warnings.append(f"Repeated asset at index {index} merged")
            labels = [*previous.labels, *labels]
            services = [*previous.services, *services]
            indices = (*previous.source_indices, index)
            review = review or previous.review_required
        assets[asset] = InventoryObservation(
            asset,
            tuple(dict.fromkeys(labels)),
            tuple(dict.fromkeys(services)),
            indices,
            review,
        )
    if not assets or sum(len(a.services) for a in assets.values()) > MAX_OBSERVATIONS:
        _reject()
    if any(a.review_required for a in assets.values()):
        warnings.append("Asset identity differs from project host. Review required.")
    return ImportPreview(
        provenance=Provenance(project_id, actor_id, source),
        source_sha256=hashlib.sha256(document).hexdigest(),
        parser_version="nmap-xml/1.0" if source == "nmap_xml" else "httpx-jsonl/1.0",
        observations=tuple(assets.values()),
        warnings=tuple(warnings),
    )

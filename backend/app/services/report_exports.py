"""Pure rendering from a single R1 snapshot. No browser, URL or filesystem resolver."""

import json
from html.parser import HTMLParser

from fpdf import FPDF
from pydantic import TypeAdapter
from pydantic_core import to_jsonable_python

from app.services.report_snapshot import ReportSnapshot
from app.services.report_templates import render

codec = TypeAdapter(ReportSnapshot)
MEDIA = {
    "html": "text/html",
    "pdf": "application/pdf",
    "json": "application/json",
    "sarif": "application/sarif+json",
}
MAX_BYTES = 4 * 1024 * 1024


class _Text(HTMLParser):
    """Extract only visible template text. Attributes are never interpreted."""

    def __init__(self, pdf: FPDF):
        super().__init__()
        self.pdf = pdf
        self.tag = ""
        self.body = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "body":
            self.body = True
        self.tag = tag

    def handle_data(self, data: str) -> None:
        if not self.body or not data.strip():
            return
        heading = self.tag in ("h1", "h2", "h3")
        if heading and self.pdf.will_page_break(20):
            self.pdf.add_page()
        self.pdf.set_font("Helvetica", "B" if heading else "", 13 if heading else 10)
        self.pdf.multi_cell(0, 7 if heading else 5, " ".join(data.split()), new_x="LMARGIN")


def _pdf(html: str) -> bytes:
    pdf = FPDF()
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, 18)
    pdf.add_page()
    text = _Text(pdf)
    text.feed(html)
    text.close()
    return bytes(pdf.output())


def _sarif(s: ReportSnapshot) -> bytes:
    results = []
    for g in s.groups:
        results.append(
            {
                "ruleId": "AEGIS.imported",
                "kind": "review",
                "level": "none",
                "message": {"text": "Synthetic imported group for review. Coverage unavailable."},
                "fingerprints": {"aegisGroup/v1": g.id},
                "properties": {
                    "outstanding": g.unresolved,
                    "records": to_jsonable_python(g.records),
                },
            }
        )
    run = {
        "tool": {"driver": {"name": "AEGIS", "rules": [{"id": "AEGIS.imported"}]}},
        "properties": {
            "project": str(s.project),
            "generated": s.generated.isoformat(),
            "partial": s.partial,
            "coverage": s.coverage,
            "synthetic": True,
            "sources": codec.dump_python(s, mode="json")["sources"],
        },
        "results": results,
    }
    return json.dumps({"version": "2.1.0", "runs": [run]}).encode()


def generate(frozen: bytes) -> dict[str, bytes]:
    if len(frozen) > MAX_BYTES:
        raise ValueError("Report exceeds limit")
    s = codec.validate_json(frozen, strict=True)
    html = render(s)
    document = codec.dump_python(s, mode="json")
    document.update(synthetic=True, partial=s.partial, source_type="imported")
    files = {
        "html": html.encode(),
        "json": json.dumps(document).encode(),
        "sarif": _sarif(s),
        "pdf": _pdf(html),
    }
    if sum(map(len, files.values())) > MAX_BYTES:
        raise ValueError("Report exceeds limit")
    return files

"""Self-contained semantic HTML. All interpolated values are text nodes."""

from collections import Counter
from datetime import datetime
from html import escape

from app.models.enums import FindingStatus, ReportType
from app.services.report_snapshot import Group, ReportSnapshot

_STYLE = """
@page { size: auto; margin: 17mm; }
body { max-width: 48rem; margin: auto; padding: 2rem; font: 1rem/1.5 system-ui,sans-serif;
       color: #162838; overflow-wrap: anywhere; }
header { border-top: .35rem solid #14675e; }
h1,h2,h3 { line-height: 1.2; break-after: avoid; }
h2 { border-bottom: 1px solid #789; padding-bottom: .3rem; }
strong,header p:first-child { color: #105b54; font-weight: bold; }
aside { border-left: .25rem solid #96560c; padding-left: 1rem; }
li { margin-block: .6rem; break-inside: avoid; }
ul { padding-left: 1.25rem; }
@media print { body { max-width: none; padding: 0; font-size: 11pt; color: black; }
               p { orphans: 3; widows: 3; } }
"""


def _time(date: datetime) -> str:
    return escape(date.isoformat(timespec="seconds"))


def _group(group: Group, index: int, technical: bool) -> str:
    status = "Open or outstanding" if group.unresolved else "Reviewed fixed"
    review = " · Source review needed" if group.needs_review else ""
    result = [f"<h3>Group {index} · {status}{review}</h3>"]
    if technical:
        result.append(f"<p>Correlation ID {escape(group.id)}</p>")
    result.append("<ul>")
    for r in group.records:
        severity = r.severity.value if r.severity else "unknown"
        action = r.status.value.replace("_", " ")
        if r.revision and r.status in (FindingStatus.FIXED, FindingStatus.ACCEPTED_RISK):
            action = "Reviewed " + action
        if r.expires:
            action += " until " + _time(r.expires)
        detail = f"<br>Batch {r.batch} · Status revision {r.revision}" if technical else ""
        result.append(
            f"<li><strong>{escape(r.issue)}</strong> · {escape(r.component)}"
            f" · Severity {escape(severity)}"
            f" · Confidence {escape(r.confidence.value)} · {escape(action)}"
            f"<br>Evidence {r.reference}{detail}</li>"
        )
    return "".join(result) + "</ul>"


def render(snapshot: ReportSnapshot) -> str:
    technical = snapshot.view == ReportType.TECHNICAL
    title = escape(snapshot.title)
    view = snapshot.view.value.title()
    total = len(snapshot.groups)
    outstanding = sum(group.unresolved for group in snapshot.groups)
    partial = " · Partial input" if snapshot.partial else ""
    sources = "".join(
        f"<li>{escape(s.tool)} · {_time(s.imported)} · "
        f"{'Partial' if s.partial else 'Parsed'} · {s.warnings} warnings · {s.rejected} rejected"
        + (f"<br>Batch {s.id}" if technical else "")
        + "</li>"
        for s in snapshot.sources
    )
    summary = ""
    if not technical and total:
        # Assign each group once. Do not silently resolve conflicting severities.
        levels: Counter[str] = Counter()
        for group in snapshot.groups:
            reported = {r.severity.value if r.severity else "unknown" for r in group.records}
            levels[next(iter(reported)) if len(reported) == 1 else "mixed"] += 1
        summary = (
            "<h2>Severity by group</h2><ul>"
            + "".join(
                f"<li>{escape(level)} · {count}</li>" for level, count in sorted(levels.items())
            )
            + "</ul>"
        )
    details = "".join(_group(g, i, technical) for i, g in enumerate(snapshot.groups, 1))
    heading = (
        "Technical evidence and reviewed actions" if technical else "Issues and reviewed actions"
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{view} report · {title}</title><style>{_STYLE}</style></head>
<body><header><p>AEGIS / {view} report · Synthetic · Imported{partial}</p>
<h1>{title}</h1><p>Project {snapshot.project}<br>Generated {_time(snapshot.generated)}</p></header>
<main><aside aria-label="Coverage limits"><strong>Coverage: {escape(snapshot.coverage)}</strong>
<p>Simulated data only. No security assessment was performed. Missing results do not establish
safety. Unavailable issue records excluded: {snapshot.withheld}.</p>
<p>Advisory only. AI suggestions are excluded from reviewed actions.</p></aside>
<h2>Group totals</h2><p>{total} groups · {outstanding} open or outstanding ·
{total - outstanding} reviewed fixed</p>
<p>Each group counts once. Accepted risks remain outstanding until resolved.</p>
{summary}<h2>Import sources</h2><ul>{sources or "<li>No batches supplied.</li>"}</ul>
<h2>{heading}</h2>{details or "<p>No reportable issue groups.</p>"}
</main></body></html>"""

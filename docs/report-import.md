# Offline report preview v1

`POST /api/v1/projects/{project_id}/report-imports/preview` accepts the raw
bytes of one local document for synthetic preview. Use the existing authenticated session
and CSRF header. The API checks current project write access, takes the
actor and project IDs from that check, and assigns the source
from the validated format. A client cannot override project or actor identity.

Send uncompressed UTF-8 with no query parameters. The
maximum body size is 65,536 bytes, including whitespace. The server applies
the limit while streaming, including requests without a content length.
Use the media type for the selected format. Every preview is treated as
synthetic, even if the document was saved from a real environment. No
document proves project ownership, service availability or a vulnerability.

## Preview and save in Findings

1. Select the intended project. Choose **Report format** and a sanitized local
   file. Use JSON for a single document, XML for Nmap, the matching JSON
   Lines option for httpx or Nuclei, and plain text for Lynis. Do not paste
   credentials, supply remote links or upload archives.
2. Choose **Preview report**. Check the source, parser version, digest prefix,
   normalized record count, duplicate warnings and any rejected lines.
   A partial result saves only accepted records. Discard it to correct the
   file first. Changing file, format or project clears the preview.
3. Choose **Import report** to send those same bytes for a fresh authorization
   and validation check. The preview alone writes no evidence. Imported rows
   inherit project, original actor, source, digest and parser from the batch.
   Coverage stays unavailable and synthetic records never count as real metrics.

The API returns an advisory `X-Aegis-Import` header of `new` or `existing`
on successful preview. A concurrent save can change that answer. On save,
`created` or `replayed` reports the actual insert outcome. A replay keeps
the original actor and 30-day evidence expiry, including after deletion.
Duplicate warnings within a document are separate from replaying a batch.
For a size error, count whitespace and line endings. Split oversized files
into independently valid documents. The 64-record limit can apply before
deduplication. See the per-format rules below.

## S1 fixture JSON

Use `application/json` for `local_json_fixture`. The S3 variant uses the same media type with a top-level `site` array.

```json
{
  "version": 1,
  "observations": [
    {"rule": "missing_label", "component": "dashboard", "severity": "INFO"}
  ]
}
```

The version must be the integer 1. Include 1–64 observations. Each row
requires exactly the three keys shown. Allowed rules are `missing_label`
and `configuration_review`. Components are `dashboard`, `api` or `worker`.
Severity uses the existing info, low, medium, high and critical levels,
case-insensitively. No free text, paths, commands, archives, raw evidence,
URLs, references or extra fields are accepted.

A successful preview returns HTTP 200 with these fields.

| Field | Meaning |
| --- | --- |
| `version`, `parser_version` | Contract 1 and parser `fixture-json/1.0` |
| `source_sha256` | Lowercase SHA-256 of the exact bytes, including whitespace |
| `provenance` | Authorized project_id and actor_id, source and synthetic=true |
| `observations` | First occurrence order, fixed title, normalized severity, zero-based source_index and synthetic=true |
| `warnings` | Index of each ignored duplicate after severity normalization |
| `coverage`, `eligible_for_metrics` | Always `unavailable` and false |

Duplicate object keys and conflicting severities for a rule and component
reject the whole document. Repeating a preview returns the same result for
the same bytes and authorized IDs. The digest identifies content and makes
no claim about authorship. This endpoint never queues work or saves reports,
findings or scan jobs.

HTTP 413 indicates an oversized body. HTTP 415 indicates unsupported media
or encoding. HTTP 422 indicates invalid data, options or version. Session,
CSRF and project access checks retain their existing 401, 403 and 404
responses. Rejections do not echo document contents.

## S2 inventory

Use the same authorized preview endpoint. These deliberately narrow subsets
accept saved documents only. They provide no tool invocation, file lookup,
DNS resolution or HTTP retrieval. If an export contains unsupported fields,
prepare a minimal local projection before submission. Do not include
commands, raw banners, credentials or evidence.

### Nmap XML 1.05

Media type `application/xml`, source `nmap_xml`, parser `nmap-xml/1.0`.
Synthetic example with an IPv6 address and optional hostname and service.

```xml
<nmaprun scanner="nmap" xmloutputversion="1.05">
  <host>
    <address addr="2001:db8::1" addrtype="ipv6"/>
    <hostnames><hostname name="demo.invalid" type="user"/></hostnames>
    <ports>
      <port protocol="tcp" portid="443">
        <state state="open"/>
        <service name="https"/>
      </port>
    </ports>
  </host>
</nmaprun>
```

- Require one or more hosts, each with exactly one IPv4 or IPv6 address
  matching its declared family. Omit MAC addresses and IPv6 zone IDs.
  Hostnames are optional ASCII DNS labels. Missing labels stay empty.
- Port entries require TCP or UDP in lowercase, a decimal port from 1 to
  65535 and one state. Only open ports appear in inventory. Closed and
  filtered ports are ignored. An absent service name remains null. Names
  are 1–63 ASCII characters starting with a letter or digit, followed by
  letters, digits or `.+_-`.
- Other accepted attributes are root version/start, host starttime/endtime,
  hostname type, service method/conf and state reason/reason_ttl. Optional
  host status accepts state/reason/reason_ttl. These fields are discarded.
- At most 64 of each element type. Expat rejects DTDs, entity declarations,
  external entities, processing instructions and CDATA. Raw exports with
  DOCTYPE, stylesheet instructions, command arguments, scripts, product
  details or run statistics are outside this subset. Unknown elements,
  attributes and non-whitespace text reject the document.

### httpx JSON Lines

Media type `application/x-ndjson`, source `httpx_jsonl`, parser
`httpx-jsonl/1.0`. Send 1–64 JSON objects, one per line. A single compact
object is supported. LF and CRLF separators and a final newline are allowed.

```jsonl
{"url":"https://demo.invalid/","status_code":200,"scheme":"https","port":"443"}
{"url":"http://[2001:db8::2]:8080","status_code":404}
```

Only `url` and integer `status_code` (100–599) are required. Optional
`scheme` and `port` (integer or decimal string) must agree with the URL.
The URL is inert service metadata inside the document. Only a lowercase
http or https scheme and an ASCII host, IPv4 or bracketed IPv6 authority
are supported, with optional explicit port and trailing slash. Default ports
are 80 and 443. No credentials, paths, query, fragment, response body,
redirect, extra keys, arrays or blank lines. The original URL is discarded.
WhatWeb and other schemas are unsupported.

### Interpretation and review

Each inventory observation contains a canonical `asset`, `labels`,
`services`, zero-based `source_indices`, `review_required` and
`synthetic: true`. There is no severity or confirmation field. The source
digest covers the original bytes. A document contains at most 64 services
after merging. The preview retains the selected project's server ID.

Nmap groups by address and httpx by URL host. IPv6 notation is compressed.
DNS names are lowercased and a trailing dot is removed. Repeated assets
produce a warning and merge distinct labels and service tuples in first-seen
order. A row needs review if neither its identifier nor any label matches
the project's saved URL host, or if any label differs. A later match cannot
clear an earlier warning. This is a lexical comparison only. Matching never
authorizes network access or changes project scope. Missing project records
return 404, denied access returns 403, and unusable project host metadata
or a malformed document returns 422. No partial import is saved.

## S3 saved ZAP JSON

Send one local UTF-8 `application/json` document to the same preview endpoint.
A top-level `site` selects the ZAP reader. The example below is synthetic.

```json
{
  "@version": "2.15.0",
  "site": [{
    "@name": "https://demo.invalid",
    "alerts": [{
      "pluginid": "12345",
      "alertRef": "12345-1",
      "riskcode": "2",
      "confidence": "3",
      "solution": "<p>Use secure cookies.</p>",
      "instances": [
        {"uri": "https://demo.invalid/login", "method": "GET"},
        {"uri": "https://demo.invalid/api/v1/users/42", "method": "POST"}
      ]
    }]
  }]
}
```

### Accepted projection

- One site, 1–64 alerts, at least one instance per alert, 64 instances
  total before deduplication, and the shared 65,536-byte limit. Optional
  `@version` must be a 2.x or 2.x.y string. Optional `@generated`,
  `@programName` and site `@host`, `@port`, `@ssl` are discarded.
- Required `pluginid` is a numeric identifier up to nine digits. Optional
  `alertRef` is a numeric ID with an optional hyphen and one to six digits.
  It becomes `alert_id`, falling back to `pluginid`. The preview retains
  `plugin_id` separately. Repeated IDs merge in input order if normalized
  ratings, remediation and plugin ID agree. Conflicts reject the document.
- Numeric codes or decimal code strings are supported. Risk codes 0–3
  map to info, low, medium and high. Missing or unknown risk yields null
  and a warning. Confidence codes 0–4 map to false_positive, low, medium,
  high and confirmed. Missing or unknown confidence yields unknown and a
  warning. `source_confidence` records the export's assessment only.
- Site `@name` and instance `uri` must be absolute ASCII HTTP(S) locations
  without user information, up to 2,048 characters. Instance `method` is
  GET, HEAD, POST, PUT, PATCH, DELETE or OPTIONS. Optional `param` is a
  string. Duplicate alert ID, method, URI and parameter combinations
  retain the first instance and warn by position. Distinct rows that
  redact to the same route can have different locators.

### Data handling

The preview returns `source=zap_json` and `parser_version=zap-json/1.0`.
A hostname differing from the saved project sets `review_required`.
No host is contacted. Only structural route segments from `_ROUTE_WORDS`
and v-prefixed one- or two-digit versions survive. Other segments become
`{redacted}`. Hosts, queries, fragments and parameter values are omitted.
An evidence locator such as `/site/0/alerts/0/instances/1` is a generated
zero-based pointer into the local source identified by its digest. It is
never fetched. The preview stores no raw evidence or database records.

The optional `solution` is limited to 4,096 characters. Paragraphs, line
breaks, lists, simple emphasis, code and anchors become plain text.
Attributes and link destinations are discarded. Recognized visible URLs
become `[link]`. Unsupported markup and suspected credentials replace
the whole remediation with `[redacted]`. Treat the result as untrusted
plain text. Free-text filtering cannot recognize every possible secret.
Remove sensitive material before submitting an export.

The reader discards alert name, description, tags, reference, count,
risk description and ancillary IDs, plus instance attack, evidence,
other information, message ID, request/response headers and bodies.
The exact accepted keys are `_ALERT_KEYS` and `_INSTANCE_KEYS` in
`backend/app/services/zap_import.py`. Unknown keys reject the document.

## S4 saved Nuclei HTTP JSON Lines

Send the local UTF-8 bytes to the existing authenticated project preview
endpoint with `Content-Type: application/jsonl`. The media type selects this
reader explicitly. The S2 httpx reader retains `application/x-ndjson`.
No template, target or reproduction data is loaded or executed. The example
below uses synthetic data and intentionally includes a malformed second line.

```jsonl
{"template-id":"fixture-review","type":"http","info":{"severity":"Medium"},"nuclei-version":"v3.2.1","matched-at":"https://demo.invalid/api/users/42?view=short"}
{
{"template-id":"fixture-review","type":"http","info":{"severity":"Medium"},"nuclei-version":"v3.2.1","matched-at":"https://demo.invalid/api/users/42?view=short"}
```

### Accepted fields

- `template-id` becomes `rule_id`. Use 1–128 ASCII letters, digits, dots,
  underscores or hyphens starting with a letter or digit.
- `type`, when present, must be `http`. `matched-at` must be an absolute
  HTTP(S) location. The shared S3 sanitizer keeps only structural route
  segments, drops host, query and fragment, and masks identifiers. A host
  mismatch sets `review_required` without changing the project.
- `info.severity` accepts info, low, medium, high and critical without
  regard to case. `original_severity` retains the original spelling.
  Unsupported or absent severity rejects the row.
- Optional `nuclei-version` or `tool-version` becomes `tool_version`.
  Supply two or three dot-separated numeric components of one to four
  digits with an optional leading lowercase v. Both fields must agree
  if present. Missing version is null.
- All other fields are ignored, including embedded commands, reproduction
  instructions, templates, template URLs, raw messages and extracted values.
  The saved document must still be valid JSON per line.

### Limits, partial previews and duplicates

The reader accepts LF or CRLF and an optional final newline. Physical line
numbers start at one. An 8,192-byte record limit excludes the line ending.
Larger records are discarded without decoding. Blank, malformed and
unsupported records generate line-numbered warnings and `rejected_lines`.
At most 64 physical lines count toward the limit, including rejected rows
and duplicates. Exceeding that limit rejects the entire preview with HTTP
422. More than 65,536 document bytes returns 413. No usable rows returns
422 with the rejected line numbers, if any.

When valid and rejected records coexist, HTTP 200 includes
`import_status: "partial"`. Otherwise `parsed` describes only decoding.
Both outcomes always have `coverage: "unavailable"` and
`eligible_for_metrics: false`. Neither constitutes a completed assessment.

The first occurrence of each rule ID, version, exact input location and
case-insensitive severity wins. Later duplicates warn and do not make the
preview partial on their own. Distinct original locations can share a
redacted route. Output stays in first-seen order with `source_line` for
each observation. The digest covers the original document including line
endings, rejected rows and duplicates. Source is `nuclei_jsonl` and parser
version is `nuclei-jsonl/1.0`.

The example produces one observation at line 1 with location
`/api/users/{redacted}`, a rejection at line 2 and a duplicate warning
at line 3. It is partial and synthetic.

## S5 source and secret findings

Send one saved UTF-8 document as `application/json` to the same preview endpoint.
Use redacted exports. The body limit is 65,536 bytes and the result limit is
64 across the document. An invalid result rejects the document. All three
formats return synthetic observations with unavailable coverage and no
contribution to metrics. No repository checkout or file access is needed.

### Semgrep JSON

`semgrep_json` accepts a nonempty `results` array. Supply `check_id` and
`path` on each result. The preview can read `start.line` and `end.line`.
The top-level `revision` and per-result `previous_path` are optional
annotations for saved exports. The parser discards `extra`, including
source lines, messages and metavariables.

```json
{"revision":"abc1234","results":[{"check_id":"demo.rule","path":"src/config.py","start":{"line":3},"end":{"line":5}}]}
```

### Redacted Gitleaks JSON

`gitleaks_json` accepts a nonempty array of summaries with `RuleID` and
`File`. Optional fields are `Commit`, `StartLine`, `EndLine` and the
rename annotation `PreviousFile`. Omit `Secret` and `Match` or use null,
empty strings, `REDACTED`, `[REDACTED]` or `***`. Other values in those
fields reject the document. Descriptions, messages, fingerprints and
author details are discarded.

```json
[{"RuleID":"demo.secret","File":"src/config.py","PreviousFile":"src/old.py","Commit":"def5678","StartLine":3}]
```

### Shared SARIF 2.1.0

`sarif` accepts nonempty runs from Semgrep and Gitleaks, identified by
`tool.driver.name` without regard to case. Each result supplies `ruleId`
and exactly one `locations[].physicalLocation`. The artifact must contain
only a repository-relative `artifactLocation.uri`. Optional fields are
`region.startLine`, `region.endLine`, `properties.previousPath` on the
result, and one `versionControlProvenance[].revisionId` per run. The reader
rejects external property files, indexed locations and URI bases. It never
loads schemas or artifacts. Snippets, messages and fixes are discarded.

### Mapping and limits

Results retain input order with a zero-based `source_index` across runs.
Two tools at the same path and line remain separate observations. The
reader never infers renames or verifies revisions. A missing revision or
start line stays null with a warning. An omitted end stays null. Lines
are positive signed 32-bit integers and an end requires a start no later
than the end. Revisions are 7–64 hexadecimal characters normalized to
lowercase. Rule IDs start with an ASCII letter or digit and may also
contain dots, underscores and hyphens, up to 128 characters.

Both path fields allow up to 512 characters with one optional leading
`./`. Each slash-separated component is 1–255 ASCII letters, digits,
dots, underscores or hyphens. Empty, dot and parent components, absolute
paths, backslashes, drive prefixes, URLs and percent escapes are rejected.
Keep secrets out of identifiers and filenames. The parser preserves valid
metadata and cannot identify arbitrary sensitive text disguised as metadata.

This preview writes no findings, scans or report files. The report and
AI samples in the regression suite are local projections of the normalized
output. No model or report service is called.

## S6 dependency evidence

Submit one saved `application/json` document to the authenticated project
preview. The 65,536-byte limit applies. Each array accepts at most 64
entries and inventory plus reported issues may total at most 64 records.
The preview uses `dependency-json/1.0`. It never installs packages, reads
manifests from disk or retrieves advisory information.

### Trivy JSON

Use integer `SchemaVersion` 2 with a `Results` array. In each result,
`Type` identifies the source ecosystem. Only `Packages` entries populate
inventory. Each `Vulnerabilities` entry supplies its own package and
installed version. A vulnerability-only export can still be reviewed.
The reader never guesses the installed version from another row.

```json
{
  "SchemaVersion": 2,
  "Results": [{
    "Type": "npm",
    "Packages": [{"Name": "demo", "Version": "1.0"}],
    "Vulnerabilities": [{
      "PkgName": "demo", "InstalledVersion": "1.0",
      "VulnerabilityID": "DEMO-1", "Severity": "HIGH",
      "SeveritySource": "vendor", "FixedVersion": "1.2, 2.1"
    }]
  }]
}
```

### Dependency-Check JSON

Use `reportSchema` string `1.1` with a `dependencies` array. Each supported
dependency has one `packages[].id` package URL of the form
`pkg:type/namespace/name@version`. Namespace and version are optional.
The type supplies the ecosystem. The reader preserves namespaces and
accepts an encoded npm scope prefix (`%40`). Other escapes, qualifiers
and subpaths are unsupported. A malformed identifier rejects the document.
A missing or ambiguous package list skips that dependency and its issues
with a warning. No identity is inferred from file paths or names.

```json
{
  "reportSchema": "1.1",
  "dependencies": [{
    "packages": [{"id": "pkg:maven/org.example/demo@1.2"}],
    "vulnerabilities": [{"name": "DEMO-2", "source": "NVD", "severity": "Medium"}]
  }]
}
```

### Interpreting the preview

- `provenance.source` is `trivy_json` or `dependency_check_json`.
  `inventory` lists packages. Each entry in `observations` is a reported
  issue with its own package, advisory ID, aliases, original severity,
  severity source and fixed versions. Records stay in input order. No
  cross-version, cross-ecosystem or alias-based merging occurs.
- Optional export annotations `Aliases` and `FixedVersions` for Trivy and
  `aliases`, `fixedVersion` and `fixedVersions` for Dependency-Check are
  supported. Use arrays of identifiers or comma-separated strings.
  Duplicate aliases and fixes within one issue are removed in order.
  References, descriptions and version ranges are never mined for fixes.
- Unknown package versions and unreported fixes are JSON null. Missing
  fixes do not establish that no fix exists. Identifiers and versions
  are restricted to simple ASCII tokens of at most 128 characters.
- `import_status` becomes `partial` for empty reports, missing inventory
  or issue lists, skipped identities, unknown package versions or reported
  errors (`Errors` or `analysisExceptions` at the document or row level).
  An explicit empty vulnerability array can be parsed with zero issues.
  Even a parsed document has unavailable coverage, synthetic provenance
  and no effect on dashboard metrics. No scan or finding is created.

## S7 TLS and configuration evidence

Use the existing authenticated project preview. Send saved testssl.sh JSON
as `application/json` or sanitized Lynis key/value lines as UTF-8
`text/plain`. Both use `configuration/1.0`, the 65,536-byte body limit and
a maximum of 64 observations. No commands, host inspection, DNS, sockets
or configuration changes are involved in parsing.

### testssl.sh

The `testssl_json` subset reads a flat array of check objects or
`scanResult[]` with `protocols[]` and `serverDefaults[]`. Supported IDs
are SSLv2, SSLv3, TLS1, TLS1_1, TLS1_2, TLS1_3, cert_expirationStatus,
cert_notBefore and cert_notAfter. Supported rows retain the ID, recognized
finding, source severity and optional numeric port. The optional annotation
`expected` supplies a desired value. The target and row indices are
zero-based. Flat rows have independent indices because their targets
cannot be safely correlated. Grouped lists and target counts are each
limited to 64.

```json
{
  "review_date": "2026-12-01",
  "valid_until": "2026-12-23",
  "scanResult": [{
    "port": "443",
    "protocols": [{"id":"TLS1_2","severity":"WARN","finding":"offered","expected":"not offered"}]
  }]
}
```

### Sanitized Lynis report

The `lynis_report` subset reads one field per line. Blank lines and
comments starting with # are ignored. Select firewall_active,
firewall_installed, ssh_permit_root_login and hardening_index (0–100).
An optional `expected_` prefix supplies an explicit expectation. For
`warning[]`, `suggestion[]`, `test_skipped[]` or `tests_skipped[]`, only
the check ID before the first pipe survives. Use two to twelve uppercase
letters, a hyphen and four digits. Source indices are one-based line numbers.

```text
review_date=2026-12-01
firewall_active=Nein
expected_firewall_active=Ja
suggestion[]=FIRE-1234|Review firewall configuration
```

### Evidence semantics

- Optional report annotations `review_date` and `valid_until` use YYYY-MM-DD
  in grouped JSON and Lynis text. The API supplies the UTC reference date.
  The validity date is inclusive. Past validity yields `expired`. Otherwise
  a supplied review date yields `dated`, and absent dates yield `undated`.
  No review date is inferred from a certificate date or import time.
  Ambiguous calendar formats are rejected. A certificate reported as
  expired can itself be undated evidence.
- Hosts, IPs, arbitrary text and unknown identifiers are withheld for all
  roles. The value allowlist includes English states and selected German
  and French equivalents, preserving original spelling. Unsupported
  values become null with a warning. Unsupported categories are omitted.
  A document with no supported observations is rejected.
- A skipped flag, recognized skip wording, SKIPPED severity or explicit
  skipped status suppresses both observation value and source severity.
  Warning and suggestion IDs contain no inferred observations or fixes.
  Every item requires review and has `verified_fix=false`. Any source OK
  label is descriptive only. Coverage remains unavailable.
- Differing values for the same property, grouped target and port produce
  a warning and remain separate. Independent documents retain their own
  source digests. No cross-document matching or automatic resolution occurs.

## S8 compatibility and replay

From `backend/`, run `.venv/bin/python -m scripts.verify_test --s8`.
The runner creates private temporary test settings and exits before service
checks. The suite needs the installed backend test dependencies. No scanner,
database, advisory service or network connection is needed.

All contract inputs and expected observations in
`backend/tests/unit/test_import_contract.py` were authored for AEGIS
from scratch. They use reserved addresses, synthetic IDs and a fake
redaction marker. No third-party report, capture or customer evidence
is redistributed. The fixtures are inline so no fixture path needs to
be opened. The original parser regressions remain in
`backend/tests/unit/test_report_import.py`. Both use the shared guard
in `backend/tests/import_support.py` during parsing to block file access,
directory enumeration, DNS, socket creation, child processes and SQL writes.
These are Python test guards, not an operating-system isolation guarantee.

The table counts **documents** by outcome, then **normalized rows**.
Each accepted or partial document returns one preview. Inventory counts
only the separate S6 inventory array. S2 assets count as observations.
Warnings count returned warning strings, excluding rejection diagnostics.
The corpus is replayed twice with identical IDs and reference date. Replays
do not increase the counts. Bytes are compared after serialization and
all fields are checked against hand-authored values, including provenance,
a separately computed input digest, parser version, unavailable coverage
and exclusion from metrics. Nuclei replay uses 17-byte chunks.

| Phase and supported subset | Input | Accepted | Partial | Rejected | Observations | Inventory | Warnings |
|---|---:|---:|---:|---:|---:|---:|---:|
| S1 fixture JSON v1 | 3 | 1 | 0 | 2 | 1 | 0 | 0 |
| S2 Nmap XML 1.05 | 3 | 1 | 0 | 2 | 1 | 0 | 1 |
| S2 httpx JSON Lines | 3 | 1 | 0 | 2 | 1 | 0 | 0 |
| S3 ZAP single-site JSON 2.x | 3 | 1 | 0 | 2 | 1 | 0 | 0 |
| S4 Nuclei HTTP JSON Lines | 4 | 1 | 1 | 2 | 2 | 0 | 1 |
| S5 Semgrep JSON | 3 | 1 | 0 | 2 | 1 | 0 | 0 |
| S5 redacted Gitleaks JSON | 3 | 1 | 0 | 2 | 1 | 0 | 0 |
| S5 SARIF 2.1.0, Semgrep or Gitleaks | 3 | 1 | 0 | 2 | 1 | 0 | 0 |
| S6 Trivy JSON schema 2 | 4 | 1 | 1 | 2 | 1 | 1 | 1 |
| S6 Dependency-Check JSON schema 1.1 | 4 | 1 | 1 | 2 | 0 | 2 | 1 |
| S7 testssl.sh flat or grouped JSON | 4 | 1 | 0 | 3 | 1 | 0 | 1 |
| S7 sanitized Lynis text | 3 | 1 | 0 | 2 | 1 | 0 | 1 |
| Disabled Bandit and WhatWeb JSON | 2 | 0 | 0 | 2 | 0 | 0 | 0 |
| **Total** | **42** | **12** | **3** | **27** | **12** | **3** | **6** |

The six exact warnings in this corpus are

- Nmap — `Asset identity differs from project host. Review required.`
- Nuclei — `Line 2: Malformed UTF-8 JSON`
- Trivy — `Empty or incomplete dependency report`
- Dependency-Check — `Dependency 0: incomplete issue data`
- testssl.sh — `Review date unavailable`
- Lynis — `Unsupported Lynis fields omitted`

### Limits and rejection behavior

- All adapters reject documents over 65,536 bytes. Each has a 65,537-byte
  negative fixture. S1 caps input observations at 64. S2 caps records and
  normalized services at 64 and XML counts per element type at 64.
  S3 caps alerts and total instances at 64, remediation at 4,096 characters.
  S4 caps physical lines at 64 and each line at 8,192 bytes. S5 caps
  results across runs at 64. S6 caps inventory plus issues at 64. S7 caps
  observations at 64. See the individual sections for field limits.
- Every adapter has a future-version rejection. An extra grouped testssl.sh
  case covers its envelope. Unversioned subsets do not accept explicit
  schema version fields such as `schema_version` or `schemaVersion`.
  Tool versions are metadata and do not establish schema compatibility.
  An unsupported Nuclei row is rejected independently. If no usable rows
  remain the document is rejected. No alternate parser is tried on failure.
- Bandit, WhatWeb, other SARIF drivers, non-HTTP Nuclei records, archives
  and formats outside the listed subsets remain unsupported. Only S4
  and S6 expose partial status. A review warning alone does not imply
  a partial import or a completed security assessment.

## D1 stored synthetic imports

Use sanitized fixtures only. The preview operation above stays
read-only. The following routes share the prefix
`/api/v1/projects/{project_id}` and the existing authenticated project
policy. The head, owner and members can read and import. A write requires
the existing session and CSRF header. A foreign project is forbidden.
Looking up another project's batch or finding under an accessible project
returns 404.

| Method | Path | Contract |
|---|---|---|
| POST | `/report-imports` | Same bounded bytes and media types as preview. Returns 200 with the stored batch and ordered observations, including on replay. |
| GET | `/report-imports` | Batch summaries, newest first with ID as tie breaker. |
| GET | `/report-imports/{batch_id}` | One batch with immutable observations and optional finding IDs. |
| GET | `/findings` | Synthetic imported findings only, ordered by first seen then ID descending. |
| GET | `/findings/{finding_id}` | Finding, batch summary and the linked observation. |

Both lists use offset (default 0) and limit (default 50, range 1–100).
The server derives the idempotency key from project ID, SHA-256 of the
exact input bytes and parser version. Whitespace changes the digest.
Concurrent retries share the original batch, importer, timestamp and
finding IDs. Different projects never share rows. A partially parsed
report has status `partial`, warnings and, for Nuclei, rejected line
numbers. An entirely invalid report returns 422 without writes. The batch,
findings, observations and audit entry commit together.

Only issue observations create potential findings. Inventory and
configuration reviews remain separate rows. Unmapped or missing severity
uses the existing informational display level. The original severity
stays in evidence when available. Coverage remains unavailable. No scan
job or scan artifact is created. No client-specified evidence attachment,
assignment, status change or AI operation is provided.

Migration `d1a674b39e20` adds import_batches and import_observations.
Project-bound foreign keys protect both links. The migration owner needs
permission to alter findings and create tables, a function and triggers
in the application schema. Ordinary updates and deletes of import history
are blocked. Project deletion retains its cascade behavior. Downgrade
refuses populated import history.

The service selects fields from typed parser output before database writes.
The database also restricts evidence keys and requires synthetic, redaction
version 1 batches. Raw documents, messages, bodies, remediation prose,
host labels and matched secret fields are excluded. Valid identifiers,
package names and repository-relative paths may themselves be sensitive.
These controls do not certify arbitrary raw reports as safe.

The frontend findings service exposes importReport, listImports, getImport,
listImported and getImported. These validate the response scope and map
API fields to the domain shape. The existing live scan and global findings
views remain separate. There is no new upload screen in D1.

## D2 correlation policy v1

`GET /api/v1/projects/{project_id}/finding-groups` uses the existing project
read policy. `findingsService.listGroups(projectId, offset, limit)` maps the
response and rejects mismatched projects. Offset defaults to 0 and limit
to 50 (maximum 100 groups). This read-only view considers all imported
issue rows in the project before pagination. It excludes jobs, inventory
and review-only observations. Memory use grows with project size.

Each response group carries a project-scoped ID, policy version, synthetic
flag, readable `merge_reason`, and `review_reasons`. Each member identifies
the original finding, batch and ordinal. Use D1 detail routes to inspect
the immutable evidence. Grouping never changes a rating, status or count
in storage. The policy has no write, scan, network or AI operations.

### Identity and expected fixture groups

| Input within one project | Expected result and rationale |
|---|---|
| Same document twice under the same parser | One batch and one member per issue through D1 idempotency. |
| Separate S1 fixture reports with the same rule on api, api and worker | Two groups, sizes 2 and 1. Component identity must match. |
| Same web rule, title and redacted /login route on two hosts | Two review singletons. Neither ZAP nor Nuclei retains enough asset and location context in D1 to correlate safely. |
| npm demo version 1 with CVE-2026-1000 and GHSA-demo-1234-abcd, plus npm demo version 2 and pip demo version 1 | Three groups, sizes 2, 1 and 1. Only the npm demo fixture pair is mapped. Exact ecosystem, package and version identify a package component within the project, without claiming the same deployment. |
| Same advisory with no exact package version | Separate review singletons. A shared unknown value cannot establish identity. |
| Unlisted advisory A claims B as an alias | Separate primary identities. The unreviewed alias raises a review reason and cannot bridge groups. Local advisory IDs include the source namespace. Exact CVE IDs can match across dependency sources. |
| Native and SARIF results for the same tool, rule, full revision, relative file and line range | One group. A changed path, revision, start, end or tool separates it. Abbreviated revisions and missing starts require review. |
| Identical identity with HIGH and Medium or differing confidence | One group retaining both member ratings and the applicable disagreement reasons. |
| Identical component and advisory in two projects | Distinct group IDs and independent membership. |

The ID is SHA-256 of a JSON array containing policy version, project UUID
and the identity fields. Unresolvable rows use their own batch UUID and
ordinal. Groups sort by ID, members by batch UUID and ordinal, and reasons
by text. The tests check all 24 input permutations for the four dependency
observations. Title, URL, risk, confidence and CWE never establish identity.

### Mapping scope

The allowlists in `app/services/correlation.py` cover synthetic fixtures
only. The npm demo alias above is a test convention from S6 and makes no
claim about public advisories. Semgrep fixture.hardcoded-credentials maps
to CWE-798 and fixture.path-traversal to CWE-22. Other rules have null CWE.
No vendor mapping catalog is enabled. Case-insensitive critical, high,
medium, low and info retain their existing AEGIS levels. Informational
maps to info. Missing or unsupported levels remain null with a review
reason, even where D1 used an informational display fallback. The raw
source rating and source confidence remain available alongside the
finding confidence. No majority vote or highest-score selection occurs.

## D3 evidence lifecycle

The following rules apply to the public API and stored imports. Earlier
sections describe the parsers' internal results. Use only authorized,
sanitized documents. Keep identifying details out of names, file paths,
package coordinates and rule IDs. Syntactically valid identifiers can
contain personal information that no pattern check can reliably detect.

### Access and retention

Each observation has a generated UUID `evidence_ref`, `expires_at`,
`deleted_at` and `retention_status`. The UUID grants no permissions.
The default retention window is 30 days from import. Existing D1 rows
inherit the original batch time. This clock is independent of a source's
review date or certificate validity. Review this default before accepting
a new class of data.

| Project operation under /api/v1/projects/{project_id} | Behavior |
|---|---|
| GET /evidence/{evidence_ref} | Read access for head, owner or member. Returns one observation with at most 65,536 bytes of JSON evidence. |
| DELETE /evidence/{evidence_ref} | Owner or head with session and CSRF. Returns 204, including on a repeat. |

These endpoints accept no path, URL or query options. A foreign project
returns 403. An unknown reference or a reference belonging to a different
accessible project returns 404. An expired, deleted or withheld item returns
410. Oversized legacy payloads fail the size predicate and return 404.
Responses use no-store and nosniff. Batch detail, finding detail and replay
return empty evidence for unavailable items. Correlation ignores those
items. The frontend findings service has getImportedEvidence and
deleteImportedEvidence methods. No automatic delete or new UI action
was added.

Expiry blocks access. Physical removal from the application's current
row is an explicit delete. Deletion locks that observation and records
one evidence.deleted audit event with the actor, opaque reference and
project ID in the same transaction. The PostgreSQL trigger allows only
a one-way transition to an empty object and a deletion timestamp with
a matching audit event. Audit failure rolls back the operation. Batch
digest, actor, audit identity, finding metadata and tombstone survive
so replay cannot recreate evidence. This is not secure erasure of
backups, PostgreSQL WAL, old row versions or copies previously downloaded.

### Data boundaries

- The evidence service projects typed fields before persistence and
  checks stored fields again on read. Credentials, headers, free-form
  bodies, contact information, source snippets, host labels and arbitrary
  nested objects are excluded. Suspicious or oversized metadata is
  rejected on import or withheld on a legacy read. Public inventory
  previews mask asset names, labels and service names. ZAP preview keeps
  only a limited vocabulary of remediation guidance.
- Safe locators include relative repository paths, line numbers, bounded
  ZAP instance pointers and redacted routes. None is dereferenced.
  Finding titles use the source category. D1 historical titles are
  masked on read without rewriting the original finding.
- Evidence access logs suppress request targets and peer addresses.
  Validation and internal failures return fixed diagnostics. The audit
  trail retains authenticated actor identity for accountability.
- The log projection contains no evidence. Local export, snapshot and
  AI projections retain only selected numeric positions and review flags.
  They never include text or raw documents. No live export or AI
  delivery service exists in this checkout. The React evidence renderer
  treats content and highlighted fragments as text.
- Forward migration d3b5a4c82f10 requires the application schema owner.
  Downgrade refuses to discard existing retention history.

## D4 · Imported finding reviews

Project readers can use `GET /api/v1/projects/{project_id}/findings/{finding_id}/history?after=0&limit=50`.
The cursor is the last revision seen, exclusive, with a maximum page of 100.
Existing findings start at revision zero without reconstructed events.
Only the project owner or a head can `PATCH` the sibling `/status` endpoint
with CSRF, `expected_revision`, `batch_id`, `status`, `reviewed: true` and a
listed `rationale`. Read the latest finding before retrying a 409 conflict.

| From | To | Rationale | Evidence or deadline |
| --- | --- | --- | --- |
| open or regressed | fixed | `remediation_verified` | Reviewer attestation against the original parsed batch |
| open or regressed | accepted_risk | `temporary_exception` or `compensating_controls` | Original parsed batch and future timezone-aware `expires_at` |
| fixed | regressed | `issue_reproduced` | Newer parsed batch after the fix with an available positive D2 identity match |
| accepted_risk | open | `acceptance_withdrawn` | Same acceptance batch |
| accepted_risk | open | `acceptance_expired` | System only, at or after the deadline |

Imports never change status. Missing issues, partial reports and incomparable
versions cannot establish a fix. Parsed synthetic reports still have unavailable
coverage. A reviewer attests to the decision independently. Evidence must remain
available for a fix, acceptance or regression. Withdrawal and expiry remain
possible after deletion. Expiry is applied on the next authorized list page
containing the finding, detail, history or review request. The stored state can
lag the deadline until that access. A system expiry has a null actor ID.

Migration `d4a6f2b50c13` requires the schema owner. Each revision links one
`finding.status_changed` audit entry and retains the actor, timestamp, reason
code, batch, unchanged confidence and affected package version or source
revision (null when unknown). These decision records survive evidence deletion.
PostgreSQL rejects event edits and deletes and guards current status updates.
Downgrade refuses to discard history. This protection assumes trusted schema
administrators.

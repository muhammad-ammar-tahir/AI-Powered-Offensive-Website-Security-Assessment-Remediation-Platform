# Dependency advisory snapshot · 2026-12-28 UTC

**Release blocked.** The operator approved [OSV](https://osv.dev/) and
[GitHub Advisory Database](https://github.com/advisories) for this review.
Codex performed local version matching against the working tree based on
`15a1e08960baa7ca9aba5bc076949d29e85194f8`. The independent dependency
reviewer owns P6-12. No exception or waiver has been granted.

## Scope and sources

This is a derived snapshot for the three AEGIS locks. The source archives
are public inputs. No package list, project content or credentials were
sent to advisory services. The snapshot omits advisory prose and source
code. It preserves affected package ranges, explicit locked version hits,
source IDs, aliases, modification times, source severity where supplied
and each version decision for records with a matching package name.
The inventory and its per-lock hashes are bound by [summary.json](summary.json).
Compare [the inventory](../../../l7/dependencies.json) when interpreting
records absent from [records.jsonl](records.jsonl).

| OSV ecosystem archive | UTC modification time | GCS generation | Bytes |
|---|---|---|---:|
| [PyPI](https://osv-vulnerabilities.storage.googleapis.com/PyPI/all.zip?generation=1798438712871159) | 06:18:33 | 1798438712871159 | 39115960 |
| [npm](https://osv-vulnerabilities.storage.googleapis.com/npm/all.zip?generation=1798442342121513) | 07:19:02 | 1798442342121513 | 225901558 |

[GitHub Advisory Database](https://github.com/github/advisory-database/tree/762e20b56416af1312449b107b38fd1136c8c184)
at commit `762e20b56416af1312449b107b38fd1136c8c184`, 09:37:29 UTC.
GitHub reported the commit unverified. GitHub data is attributed to the
GitHub Advisory Database contributors under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The [github/](github/) files are reduced factual projections of the matched
upstream JSON, with exact source URL and original SHA-256. OSV includes
GitHub records. The two sources overlap. The full GitHub tarball timed
out and was discarded as evidence. Direct checks cover the listed matches,
without an independent enumeration of every advisory added since OSV export.
The source times are individual cutoffs, not end-of-day coverage.

## Interpretation

The lock inventory includes development and optional dependencies and all
platforms. Local backend and CLI roots are excluded from registry matching.
Compare normalized PyPI names and PEP 440 versions with packaging 26.4.
Compare npm names including scopes with node-semver 6.3.2, preserving
multiple installed versions. The tested matcher uses the frontend's locked
module. Repeated paths collapse only for the same ecosystem, name and version.

Each outcome is for one affected package record and one locked version.
An explicit version match or matching range yields `affected`. Introductions
and last affected bounds are inclusive. Fix and limit bounds are exclusive.
Unsupported Git ranges, malformed bounds or insufficient range information
remain `review` unless an affected match is already established. A
`no_match` applies only to the evaluated record. An absent record, missing
severity or unresolved range gives no safety assurance. Withdrawn records
are excluded. Do not add alias counts to the number of distinct findings.

## Results

| Source | Documents read | Withdrawn excluded | Locked pairs | Pairs with package records | Affected pairs | Pairs needing Git review |
|---|---:|---:|---:|---:|---:|---:|
| PyPI | 27,478 | 657 | 95 | 36 | 3 | 13 |
| npm | 234,876 | 780 | 628 | 84 | 0 | 0 |

All 723 external name/version pairs were looked up. The 59 Python and 544
npm pairs without a matching active package record have no range decision.
The snapshot has 518 Python and 700 npm package records, including 271
and 348 distinct GitHub-reviewed IDs respectively. Evaluating all versions
gave 468 Python no-match, 45 manual review and five affected outcomes.
There were 729 npm no-match outcomes. A package may have both a match
and an unresolved record. GitHub and OSV modification timestamps differ
for the three GHSA matches. Their affected bounds and severity agree.
The retrieved archives matched the storage service's transfer checksums.
Two local runs produced byte-identical records and summary files.

## Triage and ownership

| Risk | Locked component | GitHub disposition | Owner and next check |
|---|---|---|---|
| P6-13 | backend direct python-jose 3.5.0 | [Critical](https://github.com/advisories/GHSA-3qf3-8w2g-rqmx), through 3.5.0 | Backend security. Check whether required and review removal or upgrade with auth regressions. |
| P6-14 | backend via python-jose, ecdsa 0.19.2 | [High](https://github.com/advisories/GHSA-wj6h-64fc-37mp), open-ended affected range | Backend security. Review the transitive chain and verify a supported resolution. |
| P6-15 | backend via fpdf2, Pillow 13.0.0 | [Moderate](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9), through 13.0.0 | Reporting. Review package use and rerun offline report tests after remediation. |

PYSEC-2026-4298 and PYSEC-2026-1325 overlap P6-13 and P6-14 respectively.
All three Python matches were explicit in OSV and corroborated against
the GitHub version ranges. Of the 45 Python review outcomes, 43 include
both Git and ecosystem data and two specify Git ranges alone. Independent
review must reconcile these with source revisions. No application
reachability or exploitability conclusion was made.


### Reproduce offline

Use an isolated copy with the locked backend environment and frontend
dependencies already present. Keep copies of the two approved archives in
a private input directory, named `PyPI.full.zip` and `npm.full.zip`.
Use only the generations above and check SHA-256 against the snapshot
before processing. A removed generation or a changed hash requires a new
dated review. Do not substitute a current feed in this directory.

From the repository root, with `archives` pointing to that input directory:

```bash
set -eu
snapshot=docs/security/advisories/2026-12-28
work=$(mktemp -d)
backend/.venv/bin/python scripts/test_p6_advisories.py
backend/.venv/bin/python scripts/p6_advisories.py "$archives" "$work/replay"
cmp "$work/replay/summary.json" "$snapshot/summary.json"
cmp "$work/replay/records.jsonl" "$snapshot/records.jsonl"
```

The two generated files are the OSV projection. Independently compare
every matched GHSA with its original JSON under the cited GitHub revision,
checking the original digest recorded in the corresponding projection,
package identity, bounds, withdrawal and severity. Do not treat a successful
replay as release approval. Reconcile unreviewed records and separately
review OS packages, image layers, build-only tools and the six npm bundles
without individual integrity fields. See [P6 review](../../../P6_REVIEW.md).

# AEGIS for Linux

AEGIS is a local application for reviewing saved security evidence. The React
dashboard and the `aegis` CLI use the same FastAPI project permissions.
PostgreSQL stores projects, findings and audit history. Redis and a restricted
Celery worker support report generation. The compiled dashboard, API and
authenticated WebSockets share one loopback origin.

**Current boundary** — The release accepts synthetic imports. Network testing,
scan jobs, live scope approval and external AI are disabled. A simulation or
pipeline test provides no security coverage. Missing evidence cannot establish
that a system is clean.

| I want to… | Start here |
| --- | --- |
| Check the local candidate and installation blockers | [L7 release notes](docs/l7/README.md) |
| See a report without installing anything | [Offline demonstration](#offline-demonstration) |
| Use an existing local installation | [Operator guide](docs/operator-guide.md) |
| Check CLI syntax, permissions and errors | [CLI reference](cli/README.md) |
| Prepare a developer checkout or isolated test settings | [Developer setup](docs/dev-setup.md) |
| Reproduce the verification gates | [Contributing](CONTRIBUTING.md) |
| Review risks and release conditions | [Local review](docs/P6_REVIEW.md) and [register](docs/P6_RISKS.csv) |

## Offline demonstration

1. Open the local file [docs/report-examples/preview.html](docs/report-examples/preview.html)
   in a browser. A repository hosting page may show the source instead. Use
   **Open File** on the downloaded checkout. No server, account or network is needed.
2. Find **Synthetic**, **Imported**, **Partial input** and **Coverage: Unavailable**.
   The two groups contain one outstanding issue and one reviewed fix. The
   incomplete source leaves coverage unknown.
3. Open print preview and compare the group references with
   [mixed.json](docs/report-examples/mixed.json). The JSON is a rendered-report
   snapshot. For a file the importer accepts, use the separate
   [S1 fixture](docs/report-import.md#s1-fixture-json).

## Before running the stack

The current CLI version is **0.2.0**. For a new local release, use the
[private first-run procedure](docs/operator-guide.md#first-run). The CLI
checks requirements and creates one head account on an empty database.
Existing installations should follow the operator guide for their own
storage. CLI login and a published installer remain unavailable.
See the [Linux compatibility matrix](docs/linux-compatibility.md) before choosing an installation path. No distribution has passed the full native lifecycle yet.

The [progress log](docs/progress.md) preserves earlier test results, versions
and limitations. Use the current guides for commands. No historical test
result authorizes live scanning or deployment.

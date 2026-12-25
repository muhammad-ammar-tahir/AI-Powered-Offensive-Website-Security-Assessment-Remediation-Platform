# Project exports

Use the existing authenticated session and CSRF header to POST to
`/api/v1/projects/{project_id}/reports`. Supply a JSON object with
`type` (executive or technical) and a new UUID `request_key`.
Keep that key for retries. The response includes the opaque report ID,
status, progress, formats and expiry. A 202 response can include a failed
dispatch, so inspect status before downloading.

GET the same path plus `/{report_id}` for status. When ready, append
`/download?format=pdf` (or html, json, sarif). Downloads require a current
project reader on each request. Copying a URL does not grant access.
The worker rechecks the requester's project access before rendering.
Generation uses the existing project write policy.

## Snapshot and recovery

One project and request key select one R1 snapshot. Changing the report type
on that key returns 409. For newer evidence, use a new key. Current imports
are synthetic and coverage is unavailable. SARIF 2.1.0 uses review results
with the group identity and source records in structured properties.
No working tree locations, evidence URLs, raw HTML input or AI text are
resolved. PDF uses text nodes and built-in fonts only.

The limit is 512 batches and 512 issue records per snapshot. Larger input
returns 413 without truncation. Snapshot and combined file sizes each have
a 4 MiB limit before storage encoding. The worker uses a 45 second soft and
60 second hard time limit with a prefork Celery worker. Render failure
publishes no files. Repeat the same request after a failure, or after three
minutes if a delivery was lost. A new attempt supersedes the old attempt.
The original expiry does not move.

Apply Alembic through b21ad946af12 before using the endpoints. The existing
Celery worker and Beat must be running for generation and physical cleanup.
Artifacts live in PostgreSQL. Expiry blocks access after 24 hours even
when Beat is down. Every five minutes, the expiry task removes up to 50
expired reports. Removed IDs return 404, expired rows awaiting purge return
410. A purged key may be used again. Database backups and downloaded files
have separate retention policies. An export is a historical snapshot.
Later evidence changes do not rewrite downloaded or retained reports.

## Reports, remediation and comparison

Choose an authorized project in Reports or follow the project links from
Findings, Retesting or the dashboard. Reports cover the full saved import
snapshot at generation time. The two retest selectors control the comparison
only. A partial omission remains unverified. A task marked complete still
requires review, and task approval leaves the finding status unchanged.

GET `/api/v1/projects/{project_id}/reports` lists unexpired exports, newest
first, with offset and limit. For a lost acknowledgement, **Retry request**
uses the original UUID. **Retry report** reuses the stored key after failure
or a stalled attempt. Both operate on the original snapshot. Links to ready
files use the configured API base. Downloads still require project access.

The dashboard reads `/api/v1/projects/{project_id}/reports/summary`. These
counts cover synthetic batches, ready exports, overdue tasks and tasks
awaiting review. They stay separate from security metrics. Coverage is
unavailable even when all task counts are zero.

The single-process release API starts one report-only Celery consumer with
Beat when LOCAL_REPORT_WORKER is enabled by compose.release.yaml. It listens
on the reports queue, imports only report tasks and schedules only expiry.
Leave this option off when using the normal development worker and Beat.
The deployment remains local and AI is optional.

From backend, the disposable integration check is
`.venv/bin/python -m scripts.verify_test --r5`. It uses the installed
frontend dependencies, Chromium and editable cli/.venv/bin/aegis. It
builds the non-demo dashboard in temporary storage, uses the guarded test
services and verifies the browser and CLI downloads byte for byte.

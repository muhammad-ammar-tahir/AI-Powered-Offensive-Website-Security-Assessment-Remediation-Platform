# Phase O8 Acceptance Checklist

- [x] Simulated assessments cannot be reported as real security results
  - **Evidence (Backend `pytest tests/test_scan_honesty.py -v`):** `5 passed, 1 warning in 60.67s` (`test_orchestration_test_scan_has_0_findings_and_label`, `test_simulation_scan_not_marked_as_security_assessment`, `test_real_scan_rejected_when_no_backend_registered`, `test_api_returns_execution_mode_in_response`, `test_dashboard_endpoint_does_not_count_simulation_as_real`).
  - **Evidence (Frontend `npm test -- --run`):** `9 passed (19 tests)` including `test_scan_card_shows_simulation_badge` and `test_scan_detail_shows_result_summary`.
  - **Evidence (Migration `alembic upgrade head && downgrade -1 && upgrade head`):** exited `0` (`ea990decab85 -> 93e710b912f0 -> ea990decab85 -> 93e710b912f0`).
  - **Evidence (Worker grep):** `grep -rn "asyncio.sleep" backend/app/workers/` -> `0` matches; `ScanStatus.COMPLETED` at `backend/app/workers/tasks.py:206` is guarded by `job.execution_mode in {ORCHESTRATION_TEST, SIMULATION}`.
- [x] Live browser verification of `execution_mode=orchestration_test` scan card ("Pipeline test" badge) against running `uvicorn` + `vite`

## 2026-12-22 · O8.8 application evidence

Base revision `4b495bd230ac3809028697dd75df191386deef51` with local changes.
The combined B6 and O8.8 Chromium test passed once with zero skips against
Vite preview (non-demo production build), Uvicorn and disposable PostgreSQL
and Redis. The fixture inserted one completed job and cleanup row directly.
No assessment was submitted.

- The head saw **Pipeline test — no security coverage** on the dashboard
  and detail page. The dashboard and API counted one pipeline test, zero
  real completions and zero simulations.
- The detail page showed **Local pipeline test completed with a fake supervisor.
  No security assessment was performed.** and **Cleanup completed**. The same
  job ID retained unavailable coverage and zero dispatch attempts after hard
  reload and API restart.
- An unrelated developer saw no job in the API list, zero pipeline completions,
  HTTP 403 on direct access and a UI error without the badge, before and after
  restart.

Run `uv run --frozen python -m scripts.verify_test --b6` from `backend/` in
the isolated O7 copy described in `CONTRIBUTING.md`. See
`scripts/b6/application.spec.ts` and `backend/scripts/verify_browser.py`.

### O7 rerun and release boundary

292 distinct backend passes from 300 entries, six aliases counted at source
and two host checks excluded. Vitest passed 43 tests in 10 files. Final
Playwright selections passed 4 demo, 2 ws-delivery, 23 mock-api and the
single combined B6/O8.8 test above. Zero runtime skips. Earlier socket
and mock session timeouts are recorded in `docs/progress.md`.

**Application PASS. O8 overall PARTIAL.** Host isolation remains unverified.
`test_egress_real.py` requires firewall changes, `test_worker_supervisor_real.py`
requires a real container and bridge, and Playwright `integration` requires
unsupported live network policy. All three were excluded. Default Compose
keeps privileged services disabled. Only the local-only CLI is eligible.

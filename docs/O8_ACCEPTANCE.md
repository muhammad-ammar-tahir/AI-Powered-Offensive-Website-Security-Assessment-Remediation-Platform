# Phase O8 Acceptance Checklist

- [x] Simulated assessments cannot be reported as real security results
  - **Evidence (Backend `pytest tests/test_scan_honesty.py -v`):** `5 passed, 1 warning in 60.67s` (`test_orchestration_test_scan_has_0_findings_and_label`, `test_simulation_scan_not_marked_as_security_assessment`, `test_real_scan_rejected_when_no_backend_registered`, `test_api_returns_execution_mode_in_response`, `test_dashboard_endpoint_does_not_count_simulation_as_real`).
  - **Evidence (Frontend `npm test -- --run`):** `9 passed (19 tests)` including `test_scan_card_shows_simulation_badge` and `test_scan_detail_shows_result_summary`.
  - **Evidence (Migration `alembic upgrade head && downgrade -1 && upgrade head`):** exited `0` (`ea990decab85 -> 93e710b912f0 -> ea990decab85 -> 93e710b912f0`).
  - **Evidence (Worker grep):** `grep -rn "asyncio.sleep" backend/app/workers/` -> `0` matches; `ScanStatus.COMPLETED` at `backend/app/workers/tasks.py:206` is guarded by `job.execution_mode in {ORCHESTRATION_TEST, SIMULATION}`.
- [ ] Live browser verification of `execution_mode=orchestration_test` scan card ("Pipeline test" badge) against running `uvicorn` + `vite`


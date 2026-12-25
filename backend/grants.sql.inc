-- Apply as aegis_owner after each reviewed schema upgrade.
GRANT USAGE ON SCHEMA public TO aegis;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO aegis;
REVOKE ALL ON public.audit_logs FROM PUBLIC, aegis;
GRANT SELECT, INSERT ON public.audit_logs TO aegis;
-- No user deletion or primary key edits. ON DELETE SET NULL would rewrite history.
REVOKE ALL ON public.users, public.roles, public.alembic_version FROM PUBLIC, aegis;
GRANT SELECT ON public.users, public.roles, public.alembic_version TO aegis;
-- PostgreSQL requires an updatable column for SELECT ... FOR UPDATE.
GRANT UPDATE (updated_at) ON public.users TO aegis;
GRANT INSERT, UPDATE, DELETE ON sessions, reports, ai_provider_configs TO aegis;
GRANT INSERT, UPDATE ON projects, authorized_scopes, scan_profiles, findings,
  remediation_tasks, ai_recommendations TO aegis;
GRANT INSERT ON import_batches, import_observations, finding_transitions TO aegis;
GRANT UPDATE ON import_observations TO aegis;
GRANT UPDATE (updated_at) ON project_members TO aegis;
-- Required for shared row locks. Immutable-history triggers still reject edits.
GRANT UPDATE (id) ON import_batches TO aegis;
GRANT UPDATE (revision) ON finding_transitions TO aegis;
GRANT USAGE ON SEQUENCE ai_provider_configs_id_seq TO aegis;

# Release credential rotation

## Preparation

Use a private operator session on the local installation. Disable shell tracing.
Use the protected secret store to generate a distinct 32-byte random value for
each release setting and encode each as 64 lowercase hexadecimal characters.
Store the release file outside version control. The CLI expects a regular,
single-link file owned by the invoking user, mode 0600 or 0400. Protect parent
directories and temporary copies. Keep development and test settings separate.

The five release variables are AEGIS_APP_KEY, AEGIS_SERVICE_KEY,
AEGIS_DB_ADMIN, AEGIS_DB_PASSWORD and AEGIS_REDIS_PASSWORD. Managed releases use the private [installation directory](operator-guide.md#first-run).
Preserve the generated file order and replace only the selected values.
Managed Compose commands ignore shell overrides for those five values.
Legacy releases allow shell overrides during Compose interpolation. Remove stale overrides before starting. The production process
reads injected settings and ignores development dotenv files. No secret
belongs in a VITE variable. Docker administrators can inspect container
environment values. Restrict daemon access and never attach Compose config,
environment dumps, raw logs or session cookies to a support ticket.

Before rotation, record the version, verify audit continuity, complete a
[protected backup and disposable restore](backup-recovery.md) and retain
the last known-good settings in restricted escrow. Schedule downtime.
Stop new writes and drain pending exports. Stop the API and its report
consumer, keeping the data services available for authorized maintenance.

## Change one credential family at a time

1. **Login and CSRF.** Replace AEGIS_APP_KEY. The new key invalidates old
   CSRF signatures. Existing session hashes still authorize reads. With
   writers stopped, have the authorized database operator revoke active
   sessions in the correct release database using a transaction and record
   the count in the maintenance record. The operation is
   `UPDATE public.sessions SET revoked_at = CURRENT_TIMESTAMP WHERE revoked_at IS NULL`.
   This intentionally signs out everyone. Never print tokens or restore
   revoked sessions. Recreate the API to clear process caches and sockets.
2. **Internal service authentication.** Rotate AEGIS_SERVICE_KEY independently.
   Keep privileged services disabled. Never share the signing key or service
   secret with a firewall component.
3. **PostgreSQL.** Initialization variables only create fresh accounts.
   A database operator must change the actual login password on existing
   storage using the protected interactive password prompt for the specific
   role. Match the aegis login to AEGIS_DB_PASSWORD and the postgres bootstrap
   login to AEGIS_DB_ADMIN. Test a separate connection before releasing
   maintenance access. Preserve the non-login migration owner and audit
   permissions. Never reset a volume.
4. **Redis.** Change AEGIS_REDIS_PASSWORD and recreate Redis and all
   consumers together. Confirm authenticated application, broker and results
   connections and restored sign-in. Login returns 503 during a limiter
   outage. Never flush Redis to restore access.
5. **Recovery and provider keys.** The backup key is separate binary material.
   Generate a new independent 32-byte key for future archives, verify a
   restore and retain prior keys until their archives expire. Provider
   credentials are excluded from backups. If separately provisioned, revoke
   compromised credentials at their source. Retain installation keys under
   independent protection until affected credentials have been replaced.
   The default release keeps providers disabled.

## Verify and recover

Use release doctor and status, then verify a new sign-in, an authorized CSRF
mutation, rejected old cookies, a head-only audit verification and successful
logout. Check that diagnostics contain only status information. Record date,
operator, affected key names and outcomes in the restricted change record.
Keep all key values, account data and hashes out of that record.

If validation fails, leave writes paused. Correct mismatched process overrides
and service settings together. Prefer a fresh replacement for suspected
compromise. Only return to a known-safe prior setting during a planned change
when the corresponding service also accepts it. Never restore an old database
just to revert a password. Preserve backups and audit history for investigation.

# Release audit storage and retention

## Access and retention

The release API and report worker share the PostgreSQL login `aegis`. It can
select and insert audit events. It cannot update, delete, truncate, alter the
table, assume the owner role or delete an account and trigger a historical
actor change. Disable accounts instead of deleting them. Application access
to the global log and verification summary requires a current head session.
The developer role has no access to either endpoint.

Keep the entire chain for the lifetime of this database. No automatic pruning
or rehashing is supported. The 24-hour generated report expiry and evidence
retention periods are independent. Monitor disk capacity, back up before
maintenance, restrict backup access, and test restores before retiring copies.
Protect backups as sensitive data, including older actor email and IP fields.
An organization requiring finite retention should review archive, legal hold
and destruction requirements before deployment. Removing a prefix breaks
the chain. Never change historical events to accommodate a new redaction rule.

New events record opaque targets, outcomes and only allowlisted metadata.
Import records identify the batch. Consent records distinguish accepted
decisions from refused or stale requests, independently of provider success.
Configuration changes omit credentials and provider payloads. Report attempts,
outcomes, authorized downloads and expiry are distinct. A download records
release of the response, without claiming the client saved it. Maintenance
uses a system actor. Retain the responsible operator identity in the separate
access-controlled maintenance record.

## Initialization and upgrades

For an empty volume the image renders the existing Alembic revisions offline.
PostgreSQL runs that SQL under the non-login role `aegis_owner` and applies
`backend/grants.sql.inc`. No migration credential belongs in the runtime
environment. The startup check in `app.release_policy` fails closed on an
old revision or unsafe audit permissions. PostgreSQL initialization scripts
only run on empty storage.

For an existing release, stop writers and retain an untouched backup and
the prior images. Record the verification result and independently protect
the last event count, ID and chain hash. Rehearse on a disposable restore.
Have the database operator create the non-login owner with schema usage and
creation rights. Transfer only the application objects in this dedicated
database, including functions, types and Alembic metadata. Revoke schema
creation and prior broad grants from the runtime login and PUBLIC. Check
inherited permissions and column grants too. Apply only pending Alembic
revisions as the owner, then apply the reviewed grants file as that owner.
Do not replay the fresh database initializer, stamp revisions, grant the
runtime membership in the owner role or remove a volume to bypass startup.
Run the release storage check, compare the chain and confirm a new append
before reopening writes. On failure retain the original installation and
investigate the copy. Repeat these checks after any restore.

For a reviewed account role change, an authorized maintenance operator uses
`scripts.role_maintenance` from the backend checkout with the target UUID
and `head` or `developer`. Supply `AEGIS_MAINTENANCE_URL` only through the
operator's protected process environment, using a dedicated login authorized
to assume the owner role. The command changes the role and records the target
and resulting role atomically. Repeating the same role is a no-op. No web
role management endpoint or default maintenance login is created.

## Verification and incident handling

Use authenticated GET `/api/v1/audit-logs/verify`. The no-store response
contains status, checked count and the first discontinuity, numbered from
one in ascending UTC timestamp and UUID order. Zero checked means empty.
On discontinuity follow the `X-Audit-Action` header. Pause writes, preserve
the database and backups, and compare the first divergent position with an
independently trusted copy. Escalate to the database owner. Share only the
position, count and status. Treat legacy gaps as incidents pending review.
Never repair by updating rows or regenerating hashes.

The chain detects inconsistent links. It cannot establish completeness
after suffix removal, detect a coherent rewrite by a privileged administrator,
or authenticate every assertion made by an authorized appender. Keep trusted
checkpoints separately. Direct administrative SQL bypasses application event
recording and needs independent operator oversight.

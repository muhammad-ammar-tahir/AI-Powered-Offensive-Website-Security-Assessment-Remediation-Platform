# Local authentication

Use the dashboard at the trusted [release origin](operator-guide.md).
Sign in with a provisioned account. Release databases start without default
users. For new installations use [private first run](operator-guide.md#first-run).
Never paste credentials into a command, screenshot, issue or log.

The browser sends requests to `/api/v1/auth` using cookies. These are the
current routes, relative to that prefix.

| Method and path | Behavior |
| --- | --- |
| POST `/login` | Accepts email, password and optional rememberDevice. A successful sign-in returns user metadata and sets cookies. |
| GET `/me` | Checks active session and current role. Anonymous or expired sessions receive 401. |
| POST `/refresh` | Rotates the session and bound CSRF token. The old session is revoked. |
| POST `/logout` | Revokes the session and clears cookies. |

The default `session` cookie is HttpOnly. The readable `csrf` cookie supplies
`X-CSRF-Token` on API POST, PUT, PATCH and DELETE requests except login.
The server checks the session binding. Both cookies use SameSite=Lax and
Secure in production. Keep the numeric loopback origin consistent. A browser
that rejects Secure cookies on loopback may fail to retain login. Do not
disable the flags. Leave **Remember this device** off on shared machines.

A 403 may mean failed CSRF validation, insufficient permissions or a disabled
operation. It does not imply logout. Invalid login input returns 422. Sign-in
bodies are limited to 8192 bytes. Five failures per client and account in
15 minutes can trigger 429. Wait before retrying. A limiter outage can return
503. Check service health instead of repeatedly submitting credentials.

Use [the guarded test workflow](dev-setup.md) to exercise authentication
with generated data. Keep sessions out of browser storage, terminal history
and troubleshooting transcripts.

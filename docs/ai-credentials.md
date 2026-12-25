# Local provider credentials

A1 stores one private configuration per active head account. Developers
cannot read or change it. A second head has a separate configuration.
Migration `a1b7e643fc02` disables and leaves any existing singleton
unassigned. An administrator must review legacy data separately. The
migration never guesses its owner, imports a previous credential or
rewrites its encryption. Downgrade refuses to discard owned rows.

## Installation and recovery

Provision a dedicated, randomly generated **32-byte binary** key using
the installation's secret manager. Keep it outside the checkout, images,
database and database backups. Use a private directory and a regular file
owned by the API process, mode 0400 or 0600, one link, no symlink. Set
`AI_INSTALLATION_KEY_FILE` to its absolute path or use the default
`/run/secrets/aegis_ai_key`. Only the path belongs in service settings.
In the release container provide the file read-only to the backend
(UID 10001) at the default path. The default stack does not provision
a key. The disposable release check provisions its own ephemeral file.

Do not use an application secret, service secret or provider token as
the installation key. Existing AI_API_KEY and AI_PROVIDER settings are
ignored by these routes. Each replacement uses a fresh 96-bit nonce and
AES-256-GCM from cryptography. Authenticated data binds the format,
user UUID and provider. The database contains a versioned envelope and
a constant mask. The key file is read on demand. Credential storage and retrieval never
contact providers or check remote revocation.

- To rotate a provider credential, select Rotate key and save its
  replacement. Switching remote providers requires a new credential.
  Saving a local Ollama configuration removes the remote credential.
- To rotate the installation key, coordinate a maintenance window.
  Preserve the old file in a separately protected backup, replace it
  atomically, and have each owner enter a fresh provider credential.
  There is no automatic re-encryption. Restoring the old file unlocks
  unchanged rows only. Replaced rows need the key used at replacement.
- Missing, unsafe or incorrect keys and authentication failures leave
  saved credentials locked with effective enablement false. Restore the
  matching key to recover prior settings, including prior enablement.
  Disable first to prevent reactivation. Without the original file the
  database alone cannot recover the credential. Replace or delete it.
- Disable retains the encrypted credential. Local revocation clears it
  and prevents re-enabling without replacement. Delete removes the row.
  Neither operation revokes the token at its issuer or erases historical
  backups. Revoke compromised tokens separately at the issuer.
- This protects ordinary database exports. An administrator with both
  the key and database, or control of the API process, can read secrets.
  Exclude request bodies, process memory and key files from diagnostics.

## API

Use the normal session and CSRF header for writes to
`/api/v1/ai/config`. GET returns no-store metadata. PUT creates or
replaces configuration with provider, enabled, optional write-only
apiKey, fixed redactionPolicy and a loopback-only baseUrl for Ollama.
PATCH accepts an action of `disable` or `revoke`. DELETE is idempotent.
A locked credential can be disabled, removed or replaced with a new
credential when a usable installation key is present. Enabled is a
prerequisite for explicit provider checks. No analysis runs automatically.

## A2 · Explicit availability checks

Only a head can request `POST /api/v1/ai/config/test` with a current
session and CSRF token. A3 requires the displayed provider and explicit
boolean consent. Extra fields are rejected. The server uses only the fixed
probe “Reply with OK.” This may consume quota. It returns `ok`,
`latencyMs` and an allowlisted status, never generated text, error
bodies, endpoint credentials or evidence. A successful check indicates
a nonempty text response at that moment. No service is polled in the
background. GET's `modelConfigured` indicates configuration only.

The installation supplies a model name via backend settings. All four
default to empty, including in CI. There is no default cloud model.
The existing HTTPX dependency implements the HTTP contracts directly.
SDK and API references checked on 2026-12-24 follow.

| Setting | Contract | Response |
| --- | --- | --- |
| AI_GEMINI_MODEL | [Google Gen AI SDK](https://github.com/googleapis/python-genai) · [generateContent](https://ai.google.dev/api/generate-content) | First candidate's non-thought text parts |
| AI_GROQ_MODEL | [Groq SDK](https://github.com/groq/groq-python) · [chat completions](https://console.groq.com/docs/api-reference) | First choice message content |
| AI_OPENROUTER_MODEL | [OpenRouter SDK](https://github.com/OpenRouterTeam/python-sdk) · [chat completions](https://openrouter.ai/docs/api/api-reference/chat/create-a-chat-completion) | First choice message content |
| AI_OLLAMA_MODEL | [Ollama SDK](https://github.com/ollama/ollama-python) · [chat](https://docs.ollama.com/api/chat) | Final message content with done true |

Use a bare model ID for Gemini, an ID or vendor/ID for Groq, a specific
vendor/ID for OpenRouter, and a local name with optional tag for Ollama.
Cloud API origins are fixed. OpenRouter auto-routing IDs are excluded and
[provider fallbacks](https://openrouter.ai/docs/guides/routing/provider-selection)
are disabled. No adapter switches to another provider on failure.
Ollama accepts only the saved local service on port 11434, pinned to
127.0.0.1 inside the API network namespace. A container's loopback
cannot reach the host's Ollama. Use a trusted local-only installation with
[OLLAMA_NO_CLOUD=1](https://docs.ollama.com/faq) and a preinstalled model.
Cloud-labelled models are rejected. AEGIS cannot verify the local daemon's
own routing. It never pulls models.

Each request has zero automatic retries, no redirects or environment
proxies, a 3-second connect timeout, 6-second I/O timeout and 10-second
overall deadline. The input limit is 4,096 characters. Output is limited
to 512 requested tokens, 65,536 uncompressed response bytes and 4,096
UTF-8 text bytes. Error statuses are conservative categories. For example,
404 maps to missing_model and 401/403 to invalid_key. Check service access
and model selection separately. Resolve quota or timeouts before manually
retrying. Ordinary offline workflows need no model or provider key.

## A3 · Single-use analysis permission

On an imported finding, a head can choose **Preview AI input**. The
current D4 review must be by a person and refer to that exact source
batch and finding revision. Review establishes eligibility only.
Automatic expiry, stale or different-batch reviews, inactive projects,
partial batches and unavailable or skipped observations cannot qualify.
No new approval is inferred from a scan profile or provider setting.

Both operations are authenticated, CSRF-protected POSTs under
`/api/v1/projects/{project_id}/findings/{finding_id}/ai`.

- `/preview` builds an impact-v2 instruction and canonical JSON content.
  E1 labels the current observation locally. Only its normalized severity,
  confidence, status, synthetic flag, unavailable coverage and the D3 AI
  projection of numeric positions and boolean flags are included. No
  titles, rules, links, filenames, messages, IDs or report text go to a
  provider. The UI displays the exact content, instructions, model and
  provider. No model receives the preview.
- `/analyze` accepts only the preview ticket and a strict consent boolean.
  The negative choice consumes the ticket and returns 403. An affirmative
  choice permits one attempt, including for local Ollama. Redis holds a
  session-scoped digest for up to 120 seconds. Atomic consumption prevents
  parallel reuse. The server rebuilds and compares the input, review,
  provider, model and credential configuration before dispatch. A change,
  timeout or failure requires a new preview and decision. Redis failure
  blocks sending. Confirmation is the dispatch boundary. A message already
  sent cannot be withdrawn.
- Provider instructions and JSON occupy separate roles. The adapters
  register no tools or retrieval, reject tool-call replies and never
  follow model-generated links. No reference index is used. Returned
  guidance is rendered as untrusted text after A4 validation. It cannot
  modify evidence, finding status or project settings. Review the
  guidance independently. The application cannot inspect the internal
  behavior of a separately operated model service.

## A4 · Validated advisory recommendations

The impact-v2 prompt includes the JSON schema generated from
`app.schemas.ai_recommendation.Guidance`. The single observation in the
preview has exactly one permitted reference, E1. Synthetic inputs have
unknown coverage, so the model selects cautious summary sentences,
ordered remediation items with high, medium or low priority, a limited
or unknown certainty assessment and developer verification steps from a
fixed vocabulary. This deliberately limits specificity. No free-form
instructions, markup, executable code or claims of a confirmed fix are
allowed. Remediation priority never sets finding severity.

An invalid, oversized, refused or incomplete reply produces no record.
The API checks the session, active head role, project, reviewed revision,
retention and exact summary again after inference. Only validated fields
are stored in ai_recommendations. The SHA-256 input digest covers the
exact UTF-8 preview content. The prompt version, provider, model, owner,
project, finding, revision and review state are recorded separately.
There is no raw model transcript. A new prompt version requires a fresh
preview. Replaying the same ticket fails. A new authorized request with
the same identity reuses a saved suggestion, including its rejection.
Independent tickets submitted simultaneously can each reach the provider
before a result exists. A database constraint prevents duplicate rows.

### A5 · Review and sharing

Under the same finding-scoped AI path, GET `recommendation` returns a
head's latest own suggestion for the current reviewed revision. A developer
with project read access sees only the most recently approved suggestion
still shared for that revision, or null. Refresh to see review changes.
The panel links to the local evidence and history and shows generation
time, model, uncertainty and review state.

POST `recommendation/{id}/approve` and POST `recommendation/{id}/reject`
require the owning head and CSRF. Approval shares advice with project
developers. Rejection also withdraws a previous approval. Repeated decisions
are idempotent and rejected suggestions cannot be reapproved. These decisions
change only the suggestion. Old suggestions remain stored but cannot be
retrieved through this endpoint once the source is stale or unavailable.
Downgrade refuses to discard review history.

Configuration and connection tests remain private to the head. Saving a
credential never authorizes analysis. Check the redacted preview before
allowing one send. The disposable release test uses a loopback mock inside
the test backend and requires no provider account.

# Recommended Folder Structure (Target Architecture)

Annotated mapping from the current repository layout to the target multi-service platform structure.

```text
AI-SECURITY-ASSESSMENT/
├── frontend/                              # [MOVE] Existing React + TypeScript + Vite app
│   ├── public/
│   │   └── favicon.svg                    # [MOVE] from ./public/favicon.svg
│   ├── src/
│   │   ├── app/                           # [MOVE] error-boundary.tsx, not-found.tsx, protected-route.tsx, providers.tsx, router.tsx
│   │   ├── components/
│   │   │   ├── layout/                    # [MOVE] AppShell.tsx, Sidebar.tsx, TopBar.tsx
│   │   │   ├── shared/                    # [MOVE] AiAdvisoryLabel, ConfidenceBadge, ConfirmDialog, CopyableId, EmptyState, LoadingSkeleton, PageHeader, SeverityBadge, StatusPill
│   │   │   └── ui/                        # [MOVE] 20 active shadcn/ui primitives (optionally prune 4 unused: chart, progress, scroll-area, separator)
│   │   ├── features/                      # [MOVE] ai-settings, assessments, audit-logs, auth, dashboard, findings, projects, reports, retesting
│   │   ├── hooks/                         # [MOVE] useDebounce.ts, useWebSocket.ts
│   │   ├── lib/                           # [MOVE] api-client.ts, auth-session.ts, formatters.ts (+test), query-client.ts, query-keys.ts, utils.ts, zod-schemas.ts (+test)
│   │   ├── mocks/                         # [MOVE] demo-data.ts, README.md
│   │   ├── services/                      # [MOVE] ai, audit, auth, findings, projects, reports, scans (.service.ts)
│   │   ├── styles/                        # [MOVE] index.css, tokens.css
│   │   ├── types/                         # [MOVE] domain.ts
│   │   ├── App.tsx                        # [MOVE] from ./src/App.tsx
│   │   ├── main.tsx                       # [MOVE] from ./src/main.tsx
│   │   └── vite-env.d.ts                  # [MOVE] from ./src/vite-env.d.ts
│   ├── tests/
│   │   └── e2e/smoke.spec.ts              # [MOVE] from ./tests/e2e/smoke.spec.ts
│   ├── components.json                    # [MOVE] from ./components.json
│   ├── eslint.config.js                   # [MOVE + CONFIG-EDIT] remove root design-references ignore if scoped to frontend/
│   ├── index.html                         # [MOVE] from ./index.html
│   ├── package.json                       # [MOVE] from ./package.json
│   ├── package-lock.json                  # [MOVE] from ./package-lock.json
│   ├── playwright.config.ts               # [MOVE + CONFIG-EDIT] make Chromium executable optional/CI-portable
│   ├── tsconfig.app.json                  # [MOVE] from ./tsconfig.app.json
│   ├── tsconfig.json                      # [MOVE] from ./tsconfig.json
│   ├── tsconfig.node.json                 # [MOVE + CONFIG-EDIT] include vitest.config.ts & playwright.config.ts
│   ├── vite.config.ts                     # [MOVE] from ./vite.config.ts
│   └── vitest.config.ts                   # [MOVE] from ./vitest.config.ts
│
├── backend/                               # [CREATE] FastAPI + PostgreSQL + SQLAlchemy + Alembic service
│   ├── app/
│   │   ├── api/v1/                        # [CREATE] REST & WebSocket routers matching frontend services
│   │   ├── core/                          # [CREATE] config, security/JWT, RBAC
│   │   ├── models/                        # [CREATE] SQLAlchemy ORM models
│   │   ├── schemas/                       # [CREATE] Pydantic v2 schemas mirroring src/types/domain.ts
│   │   ├── repositories/                  # [CREATE] DB persistence layer
│   │   ├── services/                      # [CREATE] Orchestration & business logic
│   │   ├── middleware/                    # [CREATE] Audit logging, CORS, error handlers
│   │   ├── dependencies/                  # [CREATE] FastAPI DI (db session, current user, head role guard)
│   │   └── main.py                        # [CREATE] FastAPI app entrypoint
│   ├── migrations/                        # [CREATE] Alembic migrations
│   ├── tests/                             # [CREATE] pytest API & auth/scope gate tests
│   └── requirements.txt                   # [CREATE] Python backend dependencies
│
├── scanner-engine/                        # [CREATE] Isolated worker & scope-validation engine
│   ├── core/                              # [CREATE] Worker runner & lifecycle
│   ├── scope/                             # [CREATE] DNS, CIDR, private/blocked-range enforcement
│   ├── modules/                           # [CREATE] Normalized wrappers (httpx, nuclei, zap, semgrep, etc.)
│   ├── evidence/                          # [CREATE] Redaction & artifact hashing
│   └── jobs/                              # [CREATE] Job queue consumer & WebSocket event emitter
│
├── ai-engine/                             # [CREATE] Advisory-only analysis layer
│   ├── providers/                         # [CREATE] Gemini, Groq, OpenRouter, Ollama adapters
│   ├── analysis/                          # [CREATE] Impact & priority rationale generator
│   ├── recommendations/                   # [CREATE] Remediation & verification instructions
│   ├── prompts/                           # [CREATE] Versioned prompt templates
│   └── schemas/                           # [CREATE] Redacted input/advisory output Pydantic schemas
│
├── shared/                                # [CREATE] Cross-service contracts & API schemas
│   ├── contracts/                         # [CREATE] OpenAPI / JSON Schema / WebSocket envelope spec
│   └── documentation/                     # [CREATE] Shared domain glossary & security invariants
│
├── design-references/                     # [PRESERVE] Existing 29 HTML/MD files at root
│   ├── ai-settings/
│   ├── audit-logs/
│   ├── dashboard/
│   ├── finding-detail/
│   ├── findings/
│   ├── live-scan/
│   ├── login/
│   ├── other-designs/
│   ├── project-registration/
│   ├── projects/
│   └── reports/
│
├── infrastructure/                        # [CREATE] Dockerfiles, Nginx reverse proxy, deployment manifests
│   ├── docker/
│   ├── nginx/
│   └── deployment/
│
├── docs/                                  # [PRESERVE + UPDATE] ARCHITECTURE_AUDIT, RESTRUCTURING_REPORT, Phase 1 docs
├── scripts/                               # [CREATE] Local dev / CI helper scripts
├── .github/workflows/                     # [CREATE] CI lint, typecheck, test, build workflows
├── .env.example                           # [CONFIG-EDIT] Unified root + service env documentation (no secrets)
├── .gitignore                             # [CONFIG-EDIT] Add Python/backend & frontend/ artifact paths
├── .prettierignore                        # [MOVE or CONFIG-EDIT] Point to frontend/ & ignore non-JS services
├── .prettierrc                            # [PRESERVE or MOVE to frontend/]
├── docker-compose.yml                     # [CREATE] Local multi-service stack (frontend, backend, postgres)
├── README.md                              # [CONFIG-EDIT] Updated multi-service quickstart
└── SECURITY.md                            # [CREATE] Responsible use, scope authorization, key handling policy
```


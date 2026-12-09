# Phase 2 Move Manifest

Source files moved: `find frontend/src -type f | wc -l` = **107** (matches pre-move `find src -type f | wc -l` = **107**).

| Old path | New path | Action | References to fix in Phase 3 |
| --- | --- | --- | --- |
| `src/` (107 files) | `frontend/src/` (107 files) | moved | Verify `@/*` alias in `frontend/tsconfig*.json`, `frontend/vite.config.ts`, `frontend/vitest.config.ts` |
| `public/favicon.svg` | `frontend/public/favicon.svg` | moved | `frontend/index.html` (`/favicon.svg`) |
| `tests/e2e/smoke.spec.ts` | `frontend/tests/e2e/smoke.spec.ts` | moved | `frontend/playwright.config.ts` (`testDir: './tests/e2e'`) |
| `index.html` | `frontend/index.html` | moved | `/src/main.tsx` (relative to `frontend/`) |
| `package.json` | `frontend/package.json` | moved | Root orchestrator `package.json` to delegate scripts |
| `package-lock.json` | `frontend/package-lock.json` | moved | None |
| `vite.config.ts` | `frontend/vite.config.ts` | moved | `resolve.alias['@']` relative to `frontend/` |
| `vitest.config.ts` | `frontend/vitest.config.ts` | moved | `resolve.alias['@']` relative to `frontend/` |
| `tsconfig.json` | `frontend/tsconfig.json` | moved | `paths: { "@/*": ["./src/*"] }` relative to `frontend/` |
| `tsconfig.app.json` | `frontend/tsconfig.app.json` | moved | `paths`, `include`, `exclude` relative to `frontend/` |
| `tsconfig.node.json` | `frontend/tsconfig.node.json` | moved | `include` (`vite.config.ts`, `vitest.config.ts`, `playwright.config.ts`) |
| `eslint.config.js` | `frontend/eslint.config.js` | moved | `globalIgnores` + `files` patterns relative to `frontend/` |
| `playwright.config.ts` | `frontend/playwright.config.ts` | moved | `testDir`, `webServer` command relative to `frontend/` |
| `components.json` | `frontend/components.json` | moved | `tailwind.css: "src/styles/index.css"` relative to `frontend/` |
| `.prettierrc` | `frontend/.prettierrc` | moved | None |
| `.prettierignore` | `frontend/.prettierignore` | moved | `globalIgnores` relative to `frontend/` |
| `design-references/` (29 files) | `design-references/` | intentionally left | Excluded from frontend lint/build |
| `docs/` | `docs/` | intentionally left | Added `PHASE_2_MOVE_MANIFEST.md` |
| `.env.example`, `.gitignore`, `README.md` | `.env.example`, `.gitignore`, `README.md` | intentionally left | Update `.gitignore` and root `package.json` in Phase 3 |


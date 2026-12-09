# Demo Mock Data (`VITE_DEMO_MODE`)

All records in `src/mocks/demo-data.ts` exist **exclusively** for offline/UI demonstration when `VITE_DEMO_MODE=true`.

## Security & Accuracy Guarantees

- **No silent fabrication:** In production (`VITE_DEMO_MODE=false` or unset), services never fall back to mock data and always call the backend API via `src/lib/api-client.ts`.
- **Visible indicator:** Whenever `VITE_DEMO_MODE=true`, the top bar renders a red `DEMO` badge so operators cannot mistake demonstration records for live assessment telemetry.
- **No real secrets:** Any masked keys (e.g. `sk-••••••••••••4f9a`) are synthetic placeholders.

## How to Disable

Set the environment variable in `.env` (or your deployment environment):

```env
VITE_DEMO_MODE=false
```

Or omit `VITE_DEMO_MODE` completely (only the exact string `'true'` enables demo mode).

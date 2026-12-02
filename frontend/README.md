# NAME — PSX Portfolio Intelligence Frontend

A Next.js App Router + TypeScript frontend for the Multi-Agent Financial Advisor FYP. The current package is a complete, responsive UI with a clearly labelled demo experience. It does **not** claim to connect to live PSX data or to backend stages that are not implemented yet.

## Requirements

- Node.js 20.9 or later
- npm 10 or later

## Run locally (Windows PowerShell)

```powershell
cd path\to\frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000`.

## Production build

```powershell
npm run typecheck
npm run build
npm run start
```

## Included screens

- Public landing page with dark navy hero and interactive globe.
- Workspace overview with demo metrics and allocation visual.
- New portfolio / rebalance onboarding flow.
- Portfolio allocation breakdown.
- Five-agent analysis and debate explainer.
- Expandable audit trail view.
- Developer run-inspector placeholder.

## Demo mode and backend integration

The app defaults to demo mode. Example portfolio values and allocation rows are illustrative UI fixtures in `src/lib/demo-data.ts` and are labelled as such in the interface.

The GitHub `main` branch checked for this package contains the shared Pydantic contracts, Risk Profiler implementation and Sector Agent implementation, but the plan still lists orchestration and the FastAPI API as later steps. The current main branch does not expose the portfolio workflow API or an OpenAPI document. Therefore this package does not invent endpoint paths or pretend that the full five-agent pipeline is callable.

When the FastAPI API is implemented:

1. Start the backend and expose its OpenAPI document at `/openapi.json`.
2. Set `NEXT_PUBLIC_API_BASE_URL` in `.env.local` to the backend origin.
3. Set `NEXT_PUBLIC_DEMO_MODE=false`.
4. Generate API types from the actual OpenAPI schema:

```powershell
npm run generate:api-types
```

5. Implement the endpoint adapter in `src/lib/api.ts` against the generated schema. Do not hand-maintain duplicate Pydantic contract types.

The expected backend integration points are documented in `FRONTEND_SPEC.md`; they are requirements for future API work, not claims that those routes currently exist.

## Notes

- The project is recommendation-only. No broker integration, order placement or trade execution is included.
- Every recommendation surface carries an educational-use disclaimer.
- The globe uses a stylised Kashmir-region overlay to include the intended product coverage. It is an illustrative visual treatment, not a legal or cadastral boundary map.
- The project name is intentionally shown as `NAME` until the team selects a final name.

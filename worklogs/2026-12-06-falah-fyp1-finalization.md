# Session 2026-12-06 — FYP1 frontend integration finalization

**Who:** Falah Hilal

## Decisions taken

- (Falah) Kept the API flow limited to new portfolios. Rebalancing remains unavailable in FYP1.
- (Falah) Kept existing company-price and fundamentals ingestion as FYP2 infrastructure. The API composition currently passes only canonical universe identifiers and sector names, plus archived news sentiment, to the Sector Agent; no company prices or fundamentals enter this runtime path.

## Work done

- (Falah) Connected the questionnaire to `POST /api/v1/runs`, including the entered capital, all required answers, `portfolio_mode: "new"`, and `as_of_date`. Stored the returned `RunResult` in session storage for the analysis page.
- (Falah) Replaced the static analysis preview with returned pipeline status, partial/failure details, Risk Profiler constraints, Macro and Sector outputs, debate arguments, portfolio allocations, citations, warnings and available audit entries. Kept the existing layout classes and added an empty state when no API result exists.
- (Falah) Disabled rebalance selection and submission in the FYP1 questionnaire. The existing landing page and dashboard were retained; the dashboard's example values remain explicitly labelled illustrative.
- (Falah) Updated API error handling to show structured backend messages where supplied, generated `frontend/src/types/api.generated.ts` from the running API OpenAPI schema, and used its RunResult types in the questionnaire and analysis pages.
- (Falah) Traced the API composition inputs: questionnaire data goes through the Risk Profiler; Macro uses local macro indicator data and retrieved SBP/macro documents; Sector uses PSX universe metadata and as-of archived news sentiment; Debate consumes the two market outputs; the Constructor receives risk constraints, debate output and capital. No company price/fundamental loader or live PSX company integration is called by the API composition. Macro and news evidence are archived real datasets, so the market evidence is not wholly synthetic/sample data.
- (Falah) Verified `GET /api/v1/health`: `ready`, pipeline configured. One synthetic-profile `POST /api/v1/runs` request on 2024-06-03 completed Risk Profiler, Macro and Sector, then Debate failed with Groq HTTP 429 (daily token limit); Portfolio Constructor was skipped. No retries were made and no provider/model settings were changed.
- (Falah) `npm run typecheck`, `npm run lint` and `npm run build` each failed before launching their tool because Node could not `lstat C:\Users\Dell` (`EPERM`). The TypeScript compiler was then invoked through a local Node module wrapper with `--noEmit` and passed (exit code 0). `git diff --check` passed. No backend tests were run because backend code was not changed.
- (Falah) No ingestion, data manifests, agent logic, prompts, schemas, API contracts, landing page, or FYP2 data infrastructure were changed. No documentation was changed beyond this worklog.

## Problems found

- The live API request could not reach Portfolio Constructor because the Groq organization daily token quota was exhausted. The runtime reported an 8m44s retry interval at the time of the failure.
- The npm launchers for lint and build remain blocked by the Node filesystem permission error. TypeScript itself passed through the direct local compiler wrapper.
- API market evidence currently includes archived real macro and news data; only the investor questionnaire used in the verification request was synthetic. Company prices and fundamentals are absent from the API Sector inputs.

## Still open

- Complete one successful live API run through Debate and Portfolio Constructor after the Groq quota resets.
- Resolve the local Node `EPERM` on `C:\Users\Dell` so the standard npm lint/build launchers can run.
- If the team intends all FYP1 market evidence to be synthetic rather than archived macro/news data, confirm that scope before changing the existing input sources.

## Next session should

1. Re-run one synthetic new-portfolio API request after Groq quota is available and confirm all five steps return successfully.
2. Run the standard frontend lint and production build after the Node filesystem access issue is resolved.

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

## Follow-up verification on 2026-12-06

### Work done

- (Falah) Restarted the existing Uvicorn API process after the local environment key replacement. `GET /api/v1/health` returned `ready` with the pipeline configured.
- (Falah) Submitted one synthetic-profile request to `POST /api/v1/runs` for 2024-06-03. Risk Profiler and Sector succeeded; Macro returned Groq HTTP 400, `Failed to generate JSON`; Debate and Portfolio Constructor were skipped. No retry or agent/prompt/model change was made.
- (Falah) Checked archived Macro inputs for the same as-of date: 176 indicators and matching citations were loaded. The sample rows retain an observation date of 2024-04-30, published time 2024-05-10T18:59:59Z, source dataset name and source citation ID; retrieval time remains separately recorded.
- (Falah) Checked the archived Sector news tags: 31,735 rows were available and five citations were eligible for the as-of date. Each item keeps its original publication date and the citation keeps the source publisher, URL and original `published_at` timestamp. Sample sources included The Express Tribune (2024-05-28), Business Recorder (2024-05-31) and The Nation (2024-06-01).
- (Falah) Reconfirmed the FYP1 composition uses PSX universe identity/sector metadata and archived news for Sector; no company-price or fundamentals loader is called by the API runtime. FYP2 ingestion files remain unchanged.
- (Falah) The first lint run found two unescaped apostrophes in the existing landing copy and questionnaire heading. Escaped only those text characters; the follow-up `npm run lint` passed with 0 errors and 8 existing unused-import warnings.
- (Falah) `npm run build` passed after stopping the dev server that was sharing `.next`; Next compiled, checked lint/types and generated all static pages.
- (Falah) The browser control runtimes both failed during initialization with `failed to write kernel assets: The system cannot find the path specified (os error 3)`. The frontend route returned HTTP 200, but no browser-rendered recommendation was verified. No standalone typecheck was run because this continuation changed only JSX text escaping; the production build included type checking.

### Still open

- A successful five-agent API run is still blocked by the Macro Agent's Groq JSON-generation HTTP 400. The Portfolio Constructor did not run in this verification.
- Browser verification of the final allocation remains incomplete because the browser-control runtime could not initialize.

## Local application verification on 2026-12-06

### Work done

- (Falah) Confirmed branch `feature/frontend-integration`, remote `origin/feature/frontend-integration`, and starting commit `ab732d5`. Preserved the pre-existing edits in the two frontend pages and this worklog, and left the untracked `backend/pipeline-smoke-test.json` unchanged and unstaged.
- (Falah) Confirmed backend `GET /api/v1/health` returned HTTP 200 and `ready`. Confirmed frontend `.env.local` points at the local API and has demo mode disabled without displaying or copying any secrets.
- (Falah) Reproduced the Macro provider failure with the repository's one-shot diagnostic script using the same model and 12,988-character prompt. Groq returned HTTP 400: generation hit `max_completion_tokens` before required `confidence_score` and `warnings` were produced. This is distinct from HTTP 429 quota/rate-limit errors.
- (Falah) Tried the diagnostic script's supported 4096-token completion cap once. Groq then returned HTTP 400 because the generated JSON was an array where the schema required an object. No model, prompt, schema, or retry setting was changed because the second failure did not establish a safe fix.
- (Falah) Ran 100 relevant API, orchestration, and agent tests; all passed. `npm run typecheck` passed. `npm run lint` passed with 0 errors and 8 existing unused-import warnings. `npm run build` passed, including Next.js lint/type validation and static generation. `git diff --check` passed.
- (Falah) Started the frontend dev server on port 3000 and opened the questionnaire in Chrome. The first attempt from `127.0.0.1:3000` failed because the backend CORS default only allows `localhost:3000`; reopening the app at `localhost:3000` produced an HTTP 200 route and successful CORS preflight. The browser questionnaire selection, navigation, zero-capital submit guard, and review screen were exercised with synthetic values.
- (Falah) Submitted a synthetic PKR 500,000 questionnaire from the browser using the allowed localhost origin. The frontend remained in its loading state during this verification; no completed RunResult or rendered recommendation was observed. The final API request outcome is unconfirmed.

### Still open

- Resolve the Groq structured-output failures before claiming successful Macro, Debate, and Portfolio Constructor completion. No output from the current browser request confirmed all five stages.
- Browser confirmation of the final recommendation remains incomplete; the submitted request had not returned a result when this entry was written.
- The local frontend dev server was started for verification and remains available on port 3000. The existing backend processes were not stopped or restarted.

### Result received after the entry above

- (Falah) The browser submission for the synthetic profile completed after the in-progress observation above. The browser navigated to `/app/analysis` and rendered a `succeeded` RunResult for 2026-12-06. Risk Profiler, Macro Agent, Sector Analyst, Debate Agent and Portfolio Constructor all showed `succeeded` in the UI.
- (Falah) Verified the rendered recommendation included per-ticker and CASH weights, amounts, rationales, tie-break audit entries, evidence citations and the educational-use disclaimer. The portfolio total was PKR 500,000, with a 70.06% CASH allocation and 29.94% allocated across the listed PSX universe tickers.
- (Falah) The full pipeline's Macro call succeeded using the normal configured model settings despite the separate Macro-only diagnostic HTTP 400 responses. The evidence supports an intermittent Groq structured-response failure; no stable code defect or justified code change was confirmed.
- (Falah) The browser API exposed the rendered page state but not console or network-panel logs. The successful navigation to the returned analysis page and rendered five successful step statuses establish that this browser request reached and completed through the API; detailed browser console diagnostics were unavailable.

### Remaining limitations

- The Macro-only Groq diagnostic remains nondeterministic: default completion was truncated and the 4096-token probe returned an array instead of the required object, while the full pipeline Macro call succeeded. These two HTTP 400s are provider/model response-generation failures, not the previously observed quota HTTP 429.
- The rendered result warns that prices are unadjusted and metrics are not attached. Company prices, fundamentals and historical point-in-time evaluation remain outside FYP1 runtime scope.

## Interface and globe finalization on 2026-12-06

### Work done

- (Falah) Removed the rebalance option, default capital amount, emergency-savings note and questionnaire privacy panel from the FYP1 questionnaire. Preserved validation and review, sent the existing API schema payload, cleared the prior session result before each request, saved only the returned run, and kept loading and real error states.
- (Falah) Connected Overview, My Portfolio, Analysis, Audit Trail and Run Inspector to the same validated session RunResult, with empty and partial-failure handling. Removed the static portfolio and agent examples. Added a working How it works page and linked the sidebar item to it.
- (Falah) Changed the homepage workspace link to Open workspace, removed decorative profile initials, and read the displayed stock and sector counts from the committed backend universe file.
- (Falah) Replaced the approximate globe overlay with the seven real Pakistan ADM1 boundary features from the documented geoBoundaries public-domain snapshot. Configured continuous rotation, drag, wheel and touch zoom, responsive resizing and no pointer-hover interaction. Added source and boundary-status notes alongside the data.
- (Falah) Added `127.0.0.1:3000` to the default FastAPI CORS origins while retaining `localhost:3000`. Updated the local frontend API URL to `http://localhost:8000` and kept demo mode disabled.
- (Falah) Did not submit a new questionnaire or call the model provider in this pass; the final live five-agent test is left for the user's manual submission.

### Checks

- (Falah) `npm run typecheck` passed.
- (Falah) `npm run lint` passed.
- (Falah) `npm run build` passed after stopping the previously started Next dev process that held the shared `.next` output. The dev server was then started again for the user's manual run.
- (Falah) `PYTHONPATH=. python -m pytest tests/api/test_api.py` passed: 4 tests.
- (Falah) FastAPI health returned `ready` with the pipeline configured. CORS preflight returned 200 and the expected allow-origin for both local frontend origins.
- (Falah) `git diff --check` passed after removing the trailing blank line reported in the globe component.

### Remaining limitation

- (Falah) No browser-driven questionnaire submission was performed in this pass. The user will perform the manual live run; this entry makes no claim about a newly completed five-agent result or a rendered result from that submission.

## Final demonstration readiness fixes on 2026-12-06

### Work done

- (Falah) Reproduced the homepage and dashboard crash in Chrome (`material.dispose is not a function`). Replaced the invalid plain-object globe material with styling applied to the globe's real material, and reversed the seven source boundary rings to render Pakistan rather than their spherical complement. Preserved continuous rotation, drag, wheel and touch zoom, responsive sizing, and disabled hover interaction.
- (Falah) Confirmed the homepage CTA links navigate to `/app/create`, `/app/create`, and `/app` respectively. Tested `/app`, `/app/create`, `/app/portfolio`, `/app/analysis`, `/app/audit`, `/app/runs` and `/app/how-it-works`; checked populated session views and clean-session empty states. Walked questionnaire steps through Review and stopped before Generate Recommendation.
- (Falah) Added a 12-minute browser request timeout to cover the latest observed 7-minute run while preventing indefinite loading. Set Groq calls to a 60-second request timeout with transport retries disabled so failures surface through the existing partial-run handling.
- (Falah) Added validation feedback for the maximum acceptable loss question. Confirmed the submitted questionnaire fields continue to match the existing API schema.
- (Falah) Searched tracked frontend source for the requested old greeting/date; neither string is present, so no unrelated date text was changed.

### Checks

- (Falah) `npm run typecheck` passed.
- (Falah) `npm run lint` passed.
- (Falah) `npm run build` passed after temporarily stopping the dev server that held `frontend/.next/trace`; the dev server was restarted on port 3000.
- (Falah) `python -m pytest tests/api/test_api.py` passed: 4 tests.
- (Falah) `git diff --check` passed. Local homepage returned HTTP 200; `/api/v1/health` returned `ready` with the pipeline configured.
- (Falah) Visually inspected the rendered globe in Chrome and confirmed only Pakistan is gold on a dark sphere. Verified automatic rotation and wheel zoom. No live model call or questionnaire submission was made in this pass.

### Follow-up

- (Falah) Add the replacement `GROQ_API_KEY` to the ignored repository-root `.env` file, then restart the backend and perform one live questionnaire run. No success claim is made for a run from this corrective pass.

## Groq TPM and world globe follow-up on 2026-12-06

### Work done

- (Falah) Confirmed the earlier Macro HTTP 413 was a TPM overrun: the logged request projected 9,411 tokens against an 8,000-token-per-minute limit. A separate historical Debate HTTP 429 identified daily token limit (TPD); no RPM error was found. Added a process-wide Groq call gate, bounded transient-429 backoff, compact ID-only citation source records, 1,600-character passage excerpts retaining both ends, and a 900-token Macro completion cap. The existing top-3 retrieval and contracts remain intact.
- (Falah) Restored the world-country layer from the installed `world-atlas` TopoJSON, excluded Pakistan's country polygon, retained all seven existing Pakistan administrative regions in gold, and normalized only the Pakistan source ring winding for `react-globe.gl`. Configured a dark globe material, continuous rotation, and disabled pointer, wheel, pan and zoom controls.

### Checks

- (Falah) `python -m pytest tests/agents tests/orchestration/test_pipeline.py` passed: 155 tests.
- (Falah) `npm run typecheck`, `npm run lint`, and `npm run build` passed before the final winding adjustment; the final visual capture shows silver/white country outlines over a dark ocean with no spherical-complement fill. The actual initial Pakistan framing and user-input gestures were not independently verified after the browser-control service stopped responding.
- (Falah) No questionnaire submission or live model-provider call was made.

### Still open

- (Falah) Verify the globe's initial Pakistan framing and disabled drag/wheel/touch interactions in a responsive local browser session, then perform one live questionnaire run after the user configures the provider key.

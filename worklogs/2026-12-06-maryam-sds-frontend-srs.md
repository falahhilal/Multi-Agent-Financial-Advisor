# Session 2026-12-06 — SDS figures for the integrated frontend, SRS alignment

**Who:** Maryam Asif

Previous worklog: [2026-12-05-maryam-final-run.md](2026-12-05-maryam-final-run.md).

## Decisions taken

- (Maryam) The SDS screen figures, screen inventory and navigation diagram
  describe branch `feature/frontend-integration` at `ffcf76f`, because that
  is where the frontend calls the API. `main` (`084f077`) still has the
  older frontend with sample data.
- (Maryam) The SDS uses the SRS v1.0 identifiers: FR-001 to FR-015,
  NFR-001 to NFR-015, use cases UC-INV-01 to UC-INV-04 and UC-RES-01, and
  test cases TC-001 to TC-020 in the traceability table.

## Work done

- (Maryam) Updated diagrams 01, 02, 03, 08a and 11 in `docs/sds/build/`
  for `ffcf76f`: workspace pages read the returned run, there are eight
  routes including How it works, and the integration branch also allows
  the CORS origin `127.0.0.1:3000`.
- (Maryam) Retook all screenshots in `docs/sds/diagrams/12-ui-design/`
  from `ffcf76f`, using the saved run `5082c57f` (as-of 2024-06-03) loaded
  into `sessionStorage`. No request went to the API or to Groq. Added
  `12h-how-it-works.png`. Exports regenerated.
- (Maryam) Built the SDS document from the FYP-I template (40 pages). It is
  not committed yet.

- (Maryam) Checked every section of the SDS against `main` (`084f077`), the
  docs, the integration branch and the SRS, and corrected what did not match:
  - the enforcement mode is not stored in the run record;
  - a missing news-tags file gives HTTP 503 when the pipeline is built;
  - the isolation test only checks imports;
  - the run record restates the answers in the profiler's rationale;
  - wrong HF paths for four news datasets and the price files;
  - nullability of several fields;
  - only two SBP document types are processed;
  - ADR-0007 is still proposed, and ADR-0008 is not merged.

  The traceability table now uses the SRS status for every row.
- (Maryam) Fixed the diagram labels that were out of date: the ERD news
  entity, the universe file in the layer diagram, the deployment caption,
  the order of composition steps in the API sequence diagram, and the Brent
  period format.

## Problems found

- The SRS says the screens are connected to the backend API. That is true
  only on `feature/frontend-integration`; it is not merged into `main`.
- The SRS names LangGraph and LlamaIndex. The code uses plain Python
  orchestration and its own ChromaDB wrapper (SDS Appendix B).
- FR-011 / NFR-001: a run takes about 4–5 minutes against the 45-second
  target.

## Still open

- Whether to commit the SDS `.docx` and `.pdf` under `docs/sds/`.
- The SDS is 40 pages against the 20–30 the team wanted; further cuts would
  remove content the template requires.
- Supervisor and co-supervisor sign-off on the SDS.

## Next session should

1. Merge `feature/frontend-integration` into `main`, or say in the SRS
   that the API wiring is on that branch.
2. Decide on the SDS page count and commit the document.

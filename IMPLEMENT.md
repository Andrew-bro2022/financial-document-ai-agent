# Financial Document AI Agent Implementation Checklist

Read [PLAN.md](PLAN.md) before starting. Inspect the project files, Git status, and available Python, Docker and Node environments. Work in this project and verify each increment before checking it off. The first delivery covers stages 1–3 with fictional PDFs.

## Layout

| Path | Purpose |
| --- | --- |
| `src/financial_agent/` | Shared Python ingestion, retrieval, metrics, workflow and CLI code |
| `db/migrations/` | PostgreSQL schema, full-text search and pgvector |
| `fixtures/` | Regenerable fictional reports and expected values |
| `data/sources.json` | Public report manifest. Generated PDFs and model files use ignored paths. |
| `eval/`, `tests/` | Evaluation labels, scoring and regression tests |
| `web/`, `reports/` | React UI, evaluation results, official source review and demo screenshot |

## 1. Fixtures, data contracts and ingestion

- [x] Lock dependencies, ignore generated files and supply a local example configuration. Generate two English PDFs with current-quarter, prior-year, year-to-date and adjusted figures, management discussion and a cross-page table.
- [x] Check the values below in CAD millions for FY2025 Q2 versus FY2024 Q2.
- [x] Define document, evidence and fact records. Preserve physical and printed pages, bounding boxes, original labels, units and cross-page table headers.
- [x] Key immutable versions by source, content hash and parser version. Validate before atomically switching the active version. Exercise repeat import, write rollback, parentheses for negative amounts, missing-value dashes, repeated headers, incorrect quarters, restatements and empty scan pages.

| Bank | Current net income | Prior-year net income | Change | YoY |
| --- | ---: | ---: | ---: | ---: |
| Maple Bank | 1,200 | 1,000 | +200 | +20.00% |
| Harbour Bank | 900 | 1,000 | −100 | −10.00% |

Verification: 16 parser and storage tests passed using a temporary in-memory PostgreSQL database served through PGlite on Windows.

## 2. Retrieval and calculations

- [x] Filter keyword retrieval and structured queries by institution, fiscal quarter and reporting basis. Use actual column periods and allocate ranked candidates per subquestion before deduplicating.
- [x] Compare compatible facts using Decimal. Calculate `(current - prior) / prior × 100` only for positive prior values. Keep the absolute change for zero or negative priors and display two decimal places using `ROUND_HALF_UP`.
- [x] Use pgvector and a versioned local embedding model. Cache embeddings and compare keyword, vector and reciprocal rank fusion on the same cases. Record the effective mode when model loading falls back to keyword.

Verification: 16 calculation and retrieval tests passed. The keyword baseline missed the same paraphrased management query that MiniLM vector search and reciprocal rank fusion both retrieved. A repeated embedding run encoded zero fragments.

## 3. Verifiable answers

- [x] Return `status, claims, calculations, evidence, missing, mode`. Cite evidence per claim and identify both fact inputs of every calculation. Support `answered`, `partial`, `insufficient_evidence` and `error`.
- [x] Add a reproducible template workflow and validate citations against active reports and PDF pages. Quote cited management content. Return explicit evidence gaps for FY2026 Q4.
- [x] Exercise initial import, repeated import, comparison, missing evidence and rollback against a temporary database. Record verified commands, sample output and limitations in the English README.

Verification: 41 tests passed against the temporary PostgreSQL/pgvector test runtime. The CLI was also run against a fresh instance for fixture generation, first import, revenue comparison and cross-page PDF export. A repeated import reused both existing versions. The keyword, vector and hybrid smoke results are recorded in [README.md](README.md).

## 4. Real reports, agent and interface

- [x] Verify official bank sources and distribution terms, select a shared quarter and manually check report values and pages. Give real and fictional corpora independent index scopes.
- [x] Add LangGraph orchestration for parsing, retrieval by subquestion, calculation, extractive generation and PDF validation. Allow one supplemental management retrieval pass before reporting gaps. Log model metadata, latency, tokens and evidence IDs.
- [x] Provide `GET /documents`, `POST /ask` and `GET /evidence/{id}` in FastAPI, with React examples, comparisons, citation navigation and empty states. Resolve documents by registered ID and display pages, headers and excerpts.
- [x] Freeze the 30-question evaluation and holdout. Report retrieval, refusal and latency per configuration. Cover unsupported conclusions with correct citations, mixed entities, incorrect units and numerical errors. Add a deterministic fixture CI workflow and a manual model-evaluation command.

Verification: RBC and Scotiabank FY2025 Q2 official figures were checked on PDF page 4 in each report. Chrome verified corpus switching, both banks' comparison results, the official page link, an uncovered quarter and the mobile layout. All three retrieval modes passed 30/30 expected statuses, 8/8 calculations and 6/6 abstentions. The [source review](reports/official-source-review.md) and [evaluation](reports/portfolio-evaluation.md) retain the details. Optional model selection and fallback use deterministic tests. No external provider was invoked.

## 5. Delivery checks

- [x] Verify local startup, migration, fixture loading, UI and CLI agreement, and persistence across a restart. Chrome and the CLI showed the same official comparison. A file-backed PGlite instance returned the stored reports after shutdown and restart, without another import.
- [x] Exercise missing models, unavailable databases, invalid references and report replacement. The full local suite passed 50 tests. Ruff, the TypeScript build and the browser checks passed.
- [x] Verify Docker Compose startup on Windows with a fresh named volume. PostgreSQL 17 and pgvector 0.8.2 loaded 2 demo and 15 official reports. Reimporting kept the active document versions. Recreating the database container with the same volume preserved report IDs, CLI and API calculations, and page-level citations without reimporting.

Compose verification: 61 Python tests, Ruff checks and the TypeScript build passed. The 30-case baseline and the 18-case expanded keyword suite matched all expected statuses, calculations and evidence gaps. The React development proxy served the official catalog and returned the RBC and Scotiabank FY2025 Q2 comparison with four citations.

## 6. Expand the official report catalog

- [x] Add RBC and Scotiabank shareholder reports for FY2025 Q1 and Q3. Verify both reported metrics, prior-year quarter columns, physical and printed pages, and the net income management excerpt for each edition.
- [x] Add bank and fiscal quarter filters to the evidence explorer. Use the selected scope in example questions and link the report list to each registered PDF.
- [x] Add TD, BMO and CIBC for FY2025 Q2. Verify both metrics and each official PDF reference for the five-bank comparison. CIBC uses printed page 2 on physical PDF page 5. Management questions report the CIBC explanation as missing.
- [x] Extend TD, BMO and CIBC coverage to FY2025 Q1 and Q3. Verify five-bank net income and revenue comparisons for each quarter, with exact source cells and printed pages.
- [x] Compare different fiscal quarters using independently imported reports and a separate citation for each input. Reconcile matching indexed disclosures and reject conflicting figures, flagged restatements and incompatible reporting bases.
- [x] Record the expanded official benchmark in a separate 18-case suite. Track Recall@5, Recall@10, citation support, calculation correctness, evidence gaps and latency. Rerun the original 30 cases as a regression baseline.
- [x] Exercise cross-quarter disagreements, restatements, incompatible currencies, blank quarterly cells with available year-to-date figures, and zero or negative baselines. Report the affected bank and period with links to the relevant evidence.

Verification: six official PDFs are active locally. All 50 Python tests, Ruff checks and the TypeScript build passed. Chrome verified both filters, FY2025 Q3 net income, FY2025 Q1 revenue and management discussion, the RBC Q3 source on PDF page 5 and the mobile layout. [Official source review](reports/official-source-review.md)

Five-bank verification: nine official PDFs are active locally, and all 52 Python tests passed. The FY2025 Q2 net income and revenue comparisons returned five rows with verified inputs and page links. Chrome also verified CIBC's page link, TD's management explanation and the two-bank Q1 filter. [Official source review](reports/official-source-review.md)

Q1–Q3 verification: 15 official PDFs are active locally with five reports per quarter. All 52 Python tests and Ruff checks passed. Chrome verified the six five-bank comparisons, TD's negative FY2024 Q3 net income baseline and CIBC's physical and printed page numbers. [Official source review](reports/official-source-review.md)

Cross-quarter verification: all 56 Python tests, Ruff checks and the TypeScript build passed. Chrome verified the baseline selector, the two original PDF citations for the RBC Q2-to-Q3 comparison, five-bank revenue, existing year-over-year results and the missing original report prompt. Reconciliation covers indexed disclosures from the reviewed source regions.

Benchmark verification: 57 Python tests passed. Keyword, vector and hybrid runs all passed the 30-case baseline and the 18 expanded cases. The report records the top-ten candidate misses on five-bank cross-quarter queries. [Portfolio evaluation](reports/portfolio-evaluation.md)

Candidate-filter verification: constrain cross-quarter ranked retrieval by the indexed fact period and consolidated quarterly scope. Verify that keyword, vector and hybrid retrieval exclude year-to-date cells and retrieve the requested quarterly column. The expanded rerun reached 100% Recall@10 across all three modes. [Before-and-after results](reports/portfolio-evaluation.md#rerun-with-fiscal-period-candidate-filtering)

Boundary verification: all 61 Python tests, Ruff checks and the TypeScript build passed. Synthetic disclosures confirmed that an affected bank's comparison can be paused while another bank's result is returned. Chrome verified the missing original report, TD's negative baseline and the conflict card's PDF link using a response fixture. The expanded keyword run passed 18/18 statuses, 14/14 calculations and 5/5 evidence gaps.

## 7. Portfolio handoff

- [x] Follow the local startup steps from a clean source copy with fresh Python and Node dependency installations and an isolated Compose volume. Generate and import both fictional reports, verify and import all 15 official PDFs, and start the API and evidence explorer.
- [x] Refresh the README with a browser screenshot and a three-query walkthrough. Verify the five-bank comparison, both original PDF links in an RBC cross-quarter comparison, and the evidence gap for an uncovered quarter.
- [x] Summarize retrieval, citation support, calculation correctness, evidence gaps and latency. Distinguish the measured template runs from the optional model-assisted workflow.
- [x] Review the files eligible for a first commit. Keep local settings, downloaded PDFs, caches, build outputs and working notes outside the commit inventory. Keep the example configuration, source manifests and demo media available.
- [x] Make the fixture workflow fail when a labelled benchmark check fails. Reproduce the workflow steps locally on an isolated database without bank PDFs or a model cache.
- [x] Document the architecture and trade-offs for a portfolio reviewer. Render the Mermaid diagram in Chrome and verify the example amounts, original PDF links and insufficient-evidence response against the running API.

Clean-copy verification downloaded 12 PDFs directly. The BMO publisher connections failed on this host, so the run reused three original BMO PDFs from local storage after checking their manifest hashes. The downloader now reports failed sources and continues retrieving the others. All 61 Python tests passed after caching the pinned MiniLM model in the clean copy. Ruff, the frontend build, the three Chrome flows, the three-mode retrieval smoke test and both keyword benchmark suites also passed. The clean copy used separate loopback ports so the existing demo could keep running.

Fixture-only verification on Windows passed 57 tests with four expected skips for official PDFs and MiniLM. The fixture benchmark passed 15/15 statuses, 16/16 citations, 4/4 calculations and 3/3 evidence gaps. A simulated incorrect status caused the workflow gate to fail. The first public main push passed the fixture workflow on GitHub Actions. [Initial hosted run](https://github.com/Andrew-bro2022/financial-document-ai-agent/actions/runs/53106158633)

Release verification used a clean clone of `v0.1.0`, locked dependencies and an isolated PostgreSQL volume. The production frontend build, first and repeat imports, English and French answer parity, cited PDF export, missing evidence response and 15-case fictional benchmark all passed. [v0.1.0 release](https://github.com/Andrew-bro2022/financial-document-ai-agent/releases/tag/v0.1.0)

## 8. Publisher edition checks

- [x] Add a read-only publisher check for the existing FY2025 source manifest. Report matching hashes, changed editions and unavailable responses in JSON. Keep the reviewed manifest, local PDFs and active database versions intact.
- [x] Verify that changed publisher content cannot replace a reviewed PDF and that an unreachable or non-PDF response does not prevent checking the remaining URLs.

Verification: all 64 Python tests and Ruff checks passed. The live check classified all 15 source URLs. Twelve publisher PDFs matched their manifest hashes and three were unavailable, leaving those editions unverified. The local manifest and PDF hashes were identical before and after the check, and the explorer still listed 15 active reports.

## 9. OCR feasibility

- [x] Rasterize both fictional reports and compare local full-page OCR with OCR on known field boxes at 150 and 300 DPI. Score exact amounts, row labels and fiscal quarter headers, and record elapsed time and field mismatches.
- [x] Verify that ordinary ingestion rejects both image-only reports. Document the limits of the experiment and the reproduction steps. Keep the OCR experiment separate from report ingestion.

Verification: two runs produced identical exact-match counts, field mismatches and scan rejections. The 300 DPI known-field crops matched 18/18 fields. Full-page OCR matched 0/18 fields at both tested resolutions. All 64 Python tests and Ruff checks passed. [OCR evaluation](reports/ocr-evaluation.md)

## 10. Local MCP tools

- [x] Expose report listing, supported questions and evidence lookup over stdio with the official Python SDK. Reuse the existing API operations and keep the MCP dependency optional.
- [x] Validate structured results, corpus isolation, malformed input and insufficient evidence with an actual MCP client and a read-only database connection. Include the stdio regression test in fixture CI.
- [x] Compare official-report answers and citations with the local FastAPI results. Document client setup and tool arguments in the README.

Verification: 65 Python tests and Ruff checks passed. The MCP and FastAPI catalogues matched for all 15 official reports. Seven repeated RBC Q2-to-Q3 answers and both original PDF citations matched exactly. Median warm response time for the one repeated query was 163.5 ms over stdio and 170.3 ms over local HTTP, excluding process startup and measured on this host. Both transports used keyword and template mode with no external inference calls.

## 11. Management search and reranking assessment

- [x] Audit scoped management passage counts before adding another ranker. Compare raw paraphrases in keyword, vector and hybrid retrieval, and record query latency and evidence gaps.
- [x] Accept two additional management question phrasings with an explicit metric, bank and fiscal quarter. Confirm the same citations and evidence gaps as the original question form.

Verification: 67 Python tests, Ruff checks and both existing keyword benchmark suites passed. Fourteen report scopes had one reviewed passage each, three had zero, and none had competing candidates. Vector and hybrid found the passage for all 42 covered paraphrase searches, and every search mode left the nine uncovered queries empty. The running API returned identical structured answers for all 34 alternate phrasings. [Management search evaluation](reports/portfolio-evaluation.md#management-search-and-reranking)

## 12. French questions

- [x] Support French questions for single facts, year-over-year comparisons, cross-quarter comparisons and management explanations. Resolve French bank aliases and quarter labels to the existing request model.
- [x] Pair French questions with ten reviewed English cases. Check equivalent calculations, citations, partial answers and evidence gaps, and reject unsupported metrics, fiscal quarters and forecasts.
- [x] Make French examples selectable in the browser. Preserve the selected bank, quarter and baseline when generating examples. Keep typed drafts in place when the example language changes.

Verification: 73 Python tests, Ruff checks and both existing keyword benchmarks passed. All ten language pairs returned identical API results in keyword, vector and hybrid modes. Chrome verified a French RBC comparison and its original PDF link. The CLI produced the same cross-quarter result, and the MCP stdio test verified French input against the English fixture answer. [Language parity results](reports/portfolio-evaluation.md#english-and-french-query-parity)

Browser preset verification passed the frontend production build and Chrome checks for English and French answer parity, draft preservation, corpus switching during report loading, both comparison metrics, management evidence, the uncovered-quarter response and the mobile layout.

## 13. Management generation evaluation

- [x] Add a management-only evaluation that runs the same labelled cases in template and model modes, including questions with evidence gaps.
- [x] Verify citation support, accepted model quotes, fallback counts, latency and partial token reporting using a controlled endpoint.
- [ ] Measure quality and cost with a configured real inference endpoint.

Verification: 74 Python tests, Ruff checks and both existing keyword benchmarks passed. The keyword template baseline passed all eight cases, supported all eight returned claims and handled both evidence gaps. A controlled local HTTP run passed all four fictional cases and exercised accepted quotes, rejected quotes and a failed request. [Management generation evaluation](reports/portfolio-evaluation.md#management-generation-evaluation)

## 14. Local startup diagnostics

- [x] Distinguish an unreachable FastAPI server, unavailable PostgreSQL, uninitialized report tables and an empty corpus. Show recovery instructions and a retry control in the explorer.
- [x] Verify that retrying the catalog keeps a typed question and that an uncovered quarter still produces an evidence gap once reports are loaded.

Verification: 77 Python tests, Ruff and the frontend build passed. Chrome verified actual FastAPI and PostgreSQL outages, an empty corpus response, retry recovery and the five-bank answer with PDF evidence. A mobile-width check verified that a typed draft survived the retry and could be submitted afterward. [Local setup](README.md#open-the-evidence-explorer)

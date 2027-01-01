# Portfolio evaluation

## Results at a glance

The results below use template answers, published bank reports and fictional fixtures. PDF verification is part of the measured answer latency.

| Benchmark | Evidence retrieval | Claims supported | Calculation questions | Evidence gaps |
| --- | --- | ---: | ---: | ---: |
| 30-case baseline across both corpora | Keyword reached 100% Recall@5 on 15 fictional cases and 15 official cases, calculated on 12 answerable cases per corpus | 32/32 | 8/8 | 6/6 |
| 18-case expanded official suite | Keyword, vector and hybrid reached 100% Recall@10 on 15 cases with labelled evidence after fiscal-period filtering | 63/63 | 14/14 | 5/5 |

Keyword answer latency on the local PGlite run was 44.0 / 159.7 ms P50 / P95 for the fictional baseline, 49.2 / 155.4 ms for the official baseline, and 433.0 / 727.6 ms for the expanded suite. Keyword is the default on this corpus. Vector and hybrid recovered a paraphrased management query in the separate smoke test.

The expanded suite uses a fixed 15-report corpus. Its Recall@5 ceiling is 60% because most comparison questions need ten source cells. The baseline includes a 12-question holdout on the same reports. The optional model-assisted mode has deterministic adapter coverage and requires a separate run to measure model quality, latency and cost.

## Data and scoring

[Portfolio v1 labels](../eval/portfolio.json) contain 30 manually source-checked English questions. Each corpus contributes 5 single facts, 4 year-over-year calculations, 3 management explanations and 3 insufficient-evidence cases. The 18 development and 12 holdout questions are enumerated in the same label file. Questions in both splits use the same reports and may share evidence. The holdout measures new questions on the indexed pages.

Evidence Recall@5 averages the fraction of required institution, page and period references found in the global top five per answerable question. Calculation scoring checks both inputs, periods, source cells, currency, units, signed change and the displayed percentage. Citation scoring checks the contents and references of each emitted claim. The regression tests cover a wrong amount, wrong currency and mixed-entity evidence.

## Measured template results

Windows, Python 3.13, a temporary PostgreSQL-compatible PGlite database, and pgvector. Vector and hybrid used Xenova/all-MiniLM-L6-v2 at revision `751bff37182d3f1213fa05d7196b954e230abad9`, with 384-dimensional normalized CPU embeddings. Retrieval latency includes connection use and query encoding with the model already loaded. Answer latency includes retrieval, calculation and PDF verification. No external model calls were used in this run.

| Evaluation set | Search | Recall@5 | Retrieval P50 / P95 | Answer P50 / P95 |
| --- | --- | ---: | ---: | ---: |
| Fictional, 15 cases | Keyword | 100.00% | 2.3 / 7.3 ms | 44.0 / 159.7 ms |
| Fictional, 15 cases | Vector | 95.83% | 5.0 / 7.7 ms | 34.0 / 120.2 ms |
| Fictional, 15 cases | Hybrid | 91.67% | 6.3 / 10.2 ms | 33.0 / 120.3 ms |
| Official, 15 cases | Keyword | 100.00% | 2.2 / 3.2 ms | 49.2 / 155.4 ms |
| Official, 15 cases | Vector | 100.00% | 5.3 / 7.5 ms | 48.4 / 155.1 ms |
| Official, 15 cases | Hybrid | 100.00% | 6.1 / 11.1 ms | 49.1 / 160.6 ms |
| Holdout, 12 cases | Keyword | 100.00% | 2.2 / 5.2 ms | 50.5 / 154.8 ms |
| Holdout, 12 cases | Vector | 96.88% | 7.0 / 9.6 ms | 40.2 / 157.7 ms |
| Holdout, 12 cases | Hybrid | 90.62% | 7.6 / 10.1 ms | 40.6 / 153.2 ms |

Each mode returned the expected status on 30/30 questions, supported 32/32 emitted claims, calculated 8/8 comparisons correctly and abstained on 6/6 missing-evidence cases with zero false refusals. Each corpus contributed 12 answerable questions for Recall@5, 16 claims, 4 comparisons and 3 missing-evidence cases. The holdout had eight answerable questions and all three modes passed 14/14 claims, 2/2 comparisons and 4/4 abstentions.

Keyword is the default on this corpus. Vector ranked a Harbour Bank prior-year cell outside the top five for each of the two fictional two-bank comparisons. Hybrid missed one Harbour Bank quarterly cell on those comparisons and another current quarter cell on the fictional two-bank fact question. The answer workflow still calculated from exact structured facts. On the separate six-question smoke test, the template keyword query retrieved both management excerpts while the benchmark's paraphrase missed them. Vector and hybrid matched the paraphrased query. These measurements are limited to the reviewed documents and supported templates.

## Expanded official benchmark

[Expanded v1 labels](../eval/expanded.json) add 18 cases over all 15 official reports. The suite includes six five-bank year-over-year comparisons, six five-bank cross-quarter comparisons, two smaller cross-quarter comparisons, three complete abstentions and one partially answerable management question. One of the smaller comparisons also expects a partial answer. Both reports and their citations are checked independently on cross-quarter questions. The gold values come from the [reviewed quarterly tables](official-source-review.md), with absolute and percentage changes calculated separately from the application. The suite uses development cases on a fixed corpus.

### Unfiltered baseline

| Search | Recall@5 | Recall@10 | Retrieval P50 / P95 | Answer P50 / P95 |
| --- | ---: | ---: | ---: | ---: |
| Keyword | 50.00% | 81.33% | 7.9 / 15.1 ms | 438.3 / 790.1 ms |
| Vector | 51.33% | 80.00% | 15.4 / 29.4 ms | 455.2 / 733.1 ms |
| Hybrid | 50.00% | 81.33% | 20.0 / 49.8 ms | 440.2 / 842.7 ms |

Recall averages across 15 cases with expected evidence, including the two partial answers. Twelve five-bank questions each require ten cells, so the top five can contain at most half of their evidence. The ceiling for the full set's mean Recall@5 is 60%. Cross-quarter prompts search each bank and report period separately. A report-period filter can still admit a prior-year cell from that report. All top-ten misses occurred on the six five-bank cross-quarter prompts. For example, keyword and hybrid omitted both CIBC current-quarter cells for the Q2-to-Q3 net income comparison. These rankings measure search candidates. The answer workflow resolves the exact reported quarterly facts and verifies each PDF cell.

All three modes matched the expected status on 18/18 cases, passed 14/14 calculation questions and supported 63/63 emitted claims. They correctly handled all five evidence gaps, including the two partial answers, with zero false refusals on fully answerable cases. Checks included TD's negative prior-year net income, the two independent RBC report citations, and missing original reports. The original 30-case suite still passed 30/30 statuses, 8/8 calculations, 32/32 claims and 6/6 missing-evidence cases in the same run.

Measurements use Python 3.13, local Windows PGlite with pgvector, the same pinned MiniLM revision above and template generation. The official source manifest SHA-256 was `e1802c9ee3acd17b4408ba22facf1758284d5d90e5443fe723acbb5d19f4e0c1`. Answer latency includes verification of the original PDFs and is specific to this local run.

### Rerun with fiscal-period candidate filtering

Cross-quarter searches now require a consolidated quarterly fact for the requested fiscal period within each requested report. The shared filter applies before keyword scoring and vector ranking. Hybrid search uses the same filtered inputs. The rerun used the same 18 questions and 15-report source manifest.

| Search | Recall@5 before → after | Recall@10 before → after | Retrieval P50 / P95 after | Answer P50 / P95 after |
| --- | ---: | ---: | ---: | ---: |
| Keyword | 50.00% → 60.00% | 81.33% → 100.00% | 7.0 / 16.8 ms | 433.0 / 727.6 ms |
| Vector | 51.33% → 60.00% | 80.00% → 100.00% | 16.2 / 35.2 ms | 467.1 / 763.1 ms |
| Hybrid | 50.00% → 60.00% | 81.33% → 100.00% | 23.0 / 52.0 ms | 444.4 / 764.7 ms |

All three modes recovered every required reference within the first ten candidates on the 15 cases with labelled evidence. Recall@5 reached the suite's 60% ceiling. All modes passed 18/18 statuses, 14/14 calculation questions, 63/63 claims and 5/5 evidence gaps. End-to-end numeric answers use structured fact resolution and document verification. The latency columns represent separate observed runs on the local host.

## Management search and reranking

The reranking audit used the two fictional reports and 15 official reports. It counted active management passages under the application's corpus, bank, report quarter, reported basis and net income filters before ranking. Fourteen scopes had one reviewed passage each. The three CIBC quarters had zero, and zero scopes had multiple candidates. A second-stage ranker cannot reorder these candidate sets or restore a passage missed in the first stage.

The retrieval experiment sent three raw paraphrases to each scope and checked whether a reviewed passage appeared in the first five results. This measures first-stage retrieval under fixed scopes. The ordinary answer route uses normalized search terms after matching a supported question. Retrieval latency includes query embedding for vector and hybrid, with the local MiniLM model already loaded. The run used PostgreSQL 17 with pgvector on Windows.

| Search | Queries with one indexed passage | Queries with no indexed passage that stayed empty | Retrieval P50 / P95 |
| --- | ---: | ---: | ---: |
| Keyword | 0/42 | 9/9 | 1.47 / 1.77 ms |
| Vector | 42/42 | 9/9 | 4.71 / 5.22 ms |
| Hybrid | 42/42 | 9/9 | 6.34 / 7.12 ms |

The answer workflow now accepts two additional English phrasings with a specified bank, metric and fiscal quarter. Across all 17 reports, the 34 alternate phrasings returned the same answer, citation or evidence gap as the original question form. No second-stage model was needed for these scopes. Reranking becomes relevant when a scope contains multiple plausible passages.

After importing both corpora, run the candidate audit and retrieval comparison with the existing vector extra. Append `--download-model` if the pinned MiniLM model is missing from the cache.

```powershell
uv run --locked --extra vector python fixtures/benchmark_management_search.py
```

## Reproduce

```powershell
uv run --locked --extra vector python -m financial_agent evaluate --suite portfolio --corpus demo --mode all
uv run --locked --extra vector python -m financial_agent evaluate --suite portfolio --corpus official --mode all
uv run --locked --extra vector python -m financial_agent evaluate --suite portfolio --corpus all --split holdout --mode all
uv run --locked --extra vector python -m financial_agent evaluate --suite expanded --corpus official --mode all
```

The optional model-assisted mode selects a source sentence and validates it against the cited excerpt. Its fallback behaviour was tested using a deterministic adapter. Run configured model inference manually with `--generation model` to measure it separately.

## Management generation evaluation

Compare both generation modes on the same eight labelled cases. The management-only filter includes questions with missing explanations. The keyword and template run matched 8/8 expected statuses, supported 8/8 returned claims, and handled 2/2 evidence gaps. Its sample answer latency on local PostgreSQL was 33.0 ms P50 and 80.4 ms P95.

```powershell
uv run --locked python -m financial_agent evaluate --suite portfolio --corpus all --mode keyword --management-only --generation template
uv run --locked python -m financial_agent evaluate --suite portfolio --corpus all --mode keyword --management-only --generation model
```

The model command requires the [configured model endpoint](../README.md#search-and-evaluation). `generation_metrics` counts each attempted model request and measures its latency. The fallback rate uses the returned management claims for which model generation was attempted. Model quote support uses the same source-label checks as the overall citation score, so fallbacks cannot raise the model quote score. Token totals include only requests with reported usage, and each total gives its reporting request count. The cost field is `null` when model requests occurred and pricing is unknown.

A controlled local HTTP endpoint validated the CLI and accounting on four fictional cases. Four requests produced two accepted source quotes and two template fallbacks. The returned claims and the evidence gap matched the labels. The endpoint reported usage for two requests, and the evaluation recorded the partial coverage. A real-model quality and cost benchmark awaits a configured endpoint.

## English and French query parity

[Ten French questions](../eval/french.json) reference existing source-checked English cases. The four fictional and six official cases cover a single fact, year-over-year and cross-quarter comparisons, a supported management explanation, a partial explanation and missing reports. The parser resolves both versions to the same metric, institutions and canonical fiscal periods. The French set checks language parity on known cases.

On local PostgreSQL and pgvector, all ten pairs matched the expected answer status and returned identical JSON within each of the three search modes. Equality covers calculation inputs, amounts, percentages, evidence IDs, PDF links and missing evidence. The timing sample includes HTTP and PDF verification through the running local app, after one warm-up per mode. Each median is based on ten requests in that language. This run used template answers without external inference calls.

| Search | Exact pairs | English median | French median |
| --- | ---: | ---: | ---: |
| Keyword | 10/10 | 132.2 ms | 123.0 ms |
| Vector | 10/10 | 128.8 ms | 112.3 ms |
| Hybrid | 10/10 | 128.2 ms | 131.0 ms |

Reproduce the keyword API parity test with both corpora available and the test database URL configured. The fictional cases also run in fixture CI.

```powershell
uv run --locked python -m pytest -q tests/test_portfolio.py::test_french_questions_preserve_api_answers
```

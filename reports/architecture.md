# Architecture and design decisions

The explorer compares reported quarterly results and lets a reviewer trace each figure back to the exact cell in a bank's PDF. Its two main boundaries are the active document version and the type of evidence the question requires.

```mermaid
flowchart TD
    PDF[Reviewed PDFs and generated fixtures] --> Ingest[Validate and import report versions]
    Ingest --> Store[(PostgreSQL and pgvector)]
    Entry[React via FastAPI or local CLI] --> Parse[Parse intent, bank, metric and fiscal periods]
    Parse --> Facts[Query structured facts for figures]
    Parse --> Search[Rank passages for management questions]
    Store --> Facts
    Store --> Search
    Search --> More[Search again once if a bank lacks a passage]
    Search --> Answer[Assemble claims, comparisons and evidence gaps]
    More --> Answer
    Facts --> Answer
    Answer --> Write[Format the answer and optionally select a source sentence]
    Write --> Verify[Verify cited cells and passages against stored PDFs]
    Store --> Verify
    Verify --> Result[Return answer, evidence links and status]
```

LangGraph coordinates parsing, retrieval, calculation, generation and validation. Each request uses a PostgreSQL repeatable-read transaction so fact selection and citation verification see the same active report versions. The CLI and API share the workflow. A local read-only MCP adapter reuses the API's catalogue, keyword and template answers, and evidence lookup. [LangGraph workflow](../src/financial_agent/workflow.py) · [FastAPI routes](../src/financial_agent/api.py) · [MCP tools](../README.md#connect-a-local-mcp-client)

English and French question templates normalize bank aliases, metrics and fiscal periods into the same request. The evidence panel shows the original English excerpt from the reviewed PDF. [Language parity results](portfolio-evaluation.md#english-and-french-query-parity)

## Walk through one answer

Ask **How did reported net income change for RBC from FY2025 Q2 to FY2025 Q3?** The API returns `answered` and uses two independently imported reports.

Run the same question from the project directory after importing the official corpus.

```powershell
uv run --locked python -m financial_agent ask --corpus official 'How did reported net income change for RBC from FY2025 Q2 to FY2025 Q3?'
```

| Input | CAD millions | Original PDF |
| --- | ---: | --- |
| FY2025 Q2 baseline | 4,390 | [Page 4](https://www.rbc.com/investor-relations/_assets-custom/pdf/2025q2_report.pdf#page=4) |
| FY2025 Q3 current | 5,414 | [Page 5](https://www.rbc.com/investor-relations/_assets-custom/pdf/2025q3_report.pdf#page=5) |

The result is **+1,024.00 CAD million (+23.33%)**. Each amount has its own evidence ID. Selecting an amount opens its evidence panel, where the reviewer can check the original row, quarter column and publisher PDF page. Requesting RBC FY2026 Q4 returns `insufficient_evidence` and identifies the missing report. [Browser walkthrough](../README.md#try-three-queries)

## Design decisions

| Decision | Why it matters |
| --- | --- |
| Store immutable report versions and activate a validated version in one transaction. | Reimporting the same edition preserves its identity. Citation verification checks the recorded file hash, physical and printed pages, and the stored regions for a cell or passage. [Storage and versioning](../src/financial_agent/storage.py) |
| Query numeric facts by bank, metric, fiscal period and reporting basis. | Calculations use `Decimal` and require compatible units and original quarterly inputs. An unresolved restatement or conflict pauses the affected bank's comparison. A zero or negative baseline keeps the absolute change and suppresses the percentage. [Fact queries](../src/financial_agent/retrieval.py) · [Calculation rules](../src/financial_agent/metrics.py) |
| Use keyword search by default for management passages. | The benchmark compares PostgreSQL full-text search, MiniLM cosine ranking and reciprocal rank fusion. Vector and hybrid recovered a paraphrased management query in the smoke test. Template mode quotes verified passages, and the optional model can select a sentence from the cited excerpt. [Retrieval results](portfolio-evaluation.md) · [Model adapter](../src/financial_agent/generation.py) |

## What the evaluation measures

Ranked retrieval and end-to-end answers are scored separately. In the expanded suite, a five-bank comparison needs ten source cells, so five ranked candidates can cover at most half of its references. Filtering cross-quarter candidates by the stored fact period raised keyword Recall@10 from **81.33% to 100%** on the 15 cases with labelled evidence. The end-to-end evaluation also passed **14/14 calculation questions** and supported **63/63 emitted claims**. [Before-and-after measurements](portfolio-evaluation.md#rerun-with-fiscal-period-candidate-filtering)

The official parser uses reviewed regions of 15 pinned editions. Its reconciliation covers the facts indexed from those regions. Automatic table detection on scans, arbitrary PDF layouts and broader restatement detection remain future work. The expanded benchmark measures the fixed FY2025 corpus. Adapter tests cover optional model-assisted generation, and model quality requires a separate evaluation. [Source coverage](official-source-review.md) · [OCR feasibility](ocr-evaluation.md) · [Evaluation summary](portfolio-evaluation.md#results-at-a-glance)

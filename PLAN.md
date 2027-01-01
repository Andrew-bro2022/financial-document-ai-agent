# Financial Document AI Agent Project Plan

Help analysts compare Canadian bank quarterly reports and verify each figure against its PDF page and source text. The portfolio targets AI Engineer, GenAI Engineer and fintech roles. It demonstrates retrieval, tool calls, numerical checks and evaluation. Read [IMPLEMENT.md](IMPLEMENT.md) for delivery status and use measured results in the portfolio.

## First end-to-end scenario

1. Select RBC, Scotiabank and a shared fiscal quarter. Show report titles, periods, fiscal quarter end dates and currencies.
2. Show current and prior-year values, absolute change and percentage change. Link each input to the PDF page and the relevant table or excerpt.
3. Answer “What did management attribute the change to?” with citations to management discussion. Report supported figures and identify missing explanations.
4. For an uncovered quarter, identify the missing bank, period or metric and the report needed to fill the gap.

## Scope

| Priority | Deliverables |
| --- | --- |
| P0 · Local demo | Regenerable English PDFs for two fictional banks, a cross-page table, structured extraction, keyword search and real vector search, citation lookup, year-over-year calculations, abstention and CLI evaluation. The offline demo handles supported questions with deterministic templates. |
| P1 · Portfolio release | Select same-quarter reports with prior-year comparatives from the official RBC and Scotiabank investor relations sites. Add supporting reports if required. Integrate LangGraph, model-generated responses, FastAPI, React, an evidence panel, evaluation results and reproduction steps. |
| P2 · Evaluation-driven expansion | Cover five banks and multiple quarters. Evaluate source change detection, OCR, an MCP tool interface, reranking and multilingual questions. Measure each change's effect on accuracy, latency and cost. |

The initial metrics are consolidated reported net income and total revenue. Preserve the raw source labels and normalized metrics. Distinguish reported from adjusted figures, quarterly from year-to-date figures, and consolidated from segment data. Prefer CAD millions. Surface the source evidence and pause comparisons for unreconciled restatements, periods, reporting basis or units. Store report dates separately from fiscal quarter end dates.

## Architecture

- Use Python and PyMuPDF to extract text and tables with physical PDF page numbers, printed page labels and bounding boxes. Flag scanned pages for future processing.
- Store evidence in PostgreSQL and embeddings in pgvector. Compare full-text search, a local vector model and hybrid retrieval. Record the model ID, revision and dimensions. Initial installation and model caching may use the network. The fixture demo can run offline afterward.
- Use LangGraph for query parsing, retrieval, calculation, writing and citation validation. Provide an adapter for local inference or a configured model API. Use Python Decimal for calculations.
- Provide a React and TypeScript question form, comparison table and evidence panel backed by a FastAPI query and source API. Use Docker Compose for local startup and GitHub Actions for fixture tests.

## Portfolio evaluation

Create 30 manually verified English questions covering single facts (10), cross-entity or cross-period calculation (8), management explanation (6) and insufficient evidence (6). Record required evidence, accepted metric aliases, expected numerical values and abstention labels. Freeze development and independent holdout splits before tuning.

| Metric | Definition | Target |
| --- | --- | --- |
| Evidence Recall@5 | Fraction of required evidence among the first five results, averaged across answerable questions | ≥ 85% |
| Citation support | Claims supported by their cited sources divided by all verifiable claims, including uncited claims | ≥ 95% |
| Calculation correctness | Check inputs, signs, units and rounding for each question. Count false abstentions as errors. | 8/8 |
| Insufficient evidence | Abstain from unsupported conclusions for all unanswerable questions and report false abstentions separately | 6/6 |

Report fixture and real-report results separately, and distinguish template and generative modes. Record denominators, failures, model and corpus versions, P50/P95 latency and observed cost. Compare keyword, vector and hybrid retrieval on the same cases before choosing a mode. Limit conclusions to the measured sample.

## Delivery

- Follow the README from a clean environment to demonstrate a successful comparison, a source lookup and an insufficient-evidence response. Keep the fictional demo available when public downloads are restricted.
- Record official URLs, retrieval times and content hashes for real reports. Publish self-created fixtures, the source manifest and an on-demand download script. Follow distribution terms for third-party reports.
- Use public or fictional data and keep credentials server-side. Start with local development and review. GitHub publication, paid services and deployment require a user decision.
- Include a readable screenshot, a startup command, a clickable evidence example, reproducible results and links to the evaluation and failure analysis in the portfolio.

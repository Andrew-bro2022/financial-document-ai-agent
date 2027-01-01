# Financial Document AI Agent

[![Fixture checks on main](https://github.com/Andrew-bro2022/financial-document-ai-agent/actions/workflows/local-checks.yml/badge.svg?branch=main&event=push)](https://github.com/Andrew-bro2022/financial-document-ai-agent/actions/workflows/local-checks.yml)

Compare reported net income and revenue for RBC, Scotiabank, TD, BMO and CIBC across FY2025 Q1–Q3. Select an amount to inspect its cited PDF page and source cell. When a comparison lacks enough evidence, the explorer identifies the affected bank and period. The workflow uses LangGraph, PostgreSQL with pgvector, FastAPI and React.

[Latest release](https://github.com/Andrew-bro2022/financial-document-ai-agent/releases/latest) · [Run locally](#run-locally) · [Try three queries](#try-three-queries) · [Architecture](reports/architecture.md) · [Evaluation summary](reports/portfolio-evaluation.md#results-at-a-glance)

[![Play the Financial Document AI Agent demo on YouTube](reports/demo-video-cover.png)](https://youtu.be/mzkDZEh9FsA)

[Watch the 70-second demo on YouTube](https://youtu.be/mzkDZEh9FsA) · [View the five-bank comparison screenshot](reports/demo-screenshot.png)

## Run locally

Use Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/). For the browser interface, use Node.js 24 with npm. Start Docker Desktop and wait for its engine to run, or use the [PGlite setup](#windows-without-docker) below. Run the commands from the project directory in PowerShell. Copy `.env.example` once for a fresh checkout.

```powershell
Copy-Item .env.example .env
docker compose up -d --wait db
uv sync --locked
uv run --locked python fixtures/generate.py
uv run --locked python -m financial_agent ingest
uv run --locked python -m financial_agent demo
```

The first import creates and activates one report version per bank. Run the same import again to see `created: false` and `activated: false` for both reports. The demo emits three JSON results covering the comparison, management discussion and the unsupported FY2026 Q4.

### Open the evidence explorer

After ingesting reports, start the API and React dev server in separate terminals from the project directory. If using PGlite, set the database connection string in the API terminal as well. The `vector` extra enables the optional vector and hybrid search modes. Run the evaluation command with `--download-model` to cache MiniLM before selecting either mode in the browser.

```powershell
uv run --locked --extra vector python -m uvicorn financial_agent.api:app --host 127.0.0.1 --port 8000 --reload --reload-dir src
```

```powershell
npm --prefix web ci
npm --prefix web run dev
```

Open [Financial Document Explorer](http://127.0.0.1:5173). Select **Fictional banks** or **Official reports**. Use **Bank** and **Fiscal quarter** to filter the report list and set the scope of the example questions. Select **Net income YoY** or **Revenue YoY** and run the question. Click a figure to inspect its report, period, cell and PDF page. FastAPI exposes `GET /documents`, `POST /ask` and `GET /evidence/{id}`. Each accepts a corpus selection, and the API schema is available at [localhost:8000/docs](http://127.0.0.1:8000/docs).

The development API reloads when Python files under `src` change. After updating the project with an older API process still running, restart that process once so it loads the current source manifest schema.

If the explorer cannot load reports, check the setup message and select **Reload reports** after fixing the cause.

| Setup message | Recovery |
| --- | --- |
| Cannot reach FastAPI | Start Uvicorn on port 8000 with the command above. |
| Database connection is not configured | Copy `.env.example` to `.env` or set a valid `FINANCIAL_AGENT_DATABASE_URL` for the API process. |
| Cannot connect to PostgreSQL | Start the database and check the connection string. |
| Report storage is not initialized or the selected corpus has no reports | Generate and ingest the [fictional reports](#run-locally) or [download and ingest the official reports](#add-the-official-reports). |

Once a corpus is ready, an uncovered quarter can still return an insufficient-evidence answer with the reports needed for that question.

### Add the official reports

```powershell
uv run --locked python fixtures/download_official.py
uv run --locked python -m financial_agent ingest --corpus official
uv run --locked python -m financial_agent ask --corpus official 'How did reported net income change year over year for RBC, Scotiabank, TD, BMO, and CIBC in FY2025 Q2?'
```

The downloader verifies 15 published PDFs against the [source manifest](data/official-sources.json). RBC, Scotiabank, TD, BMO and CIBC each have reports for FY2025 Q1, Q2 and Q3. Each report supplies the corresponding FY2024 figures for year-over-year calculations. **Available reports** lists independently imported PDFs with quarter-end and publication dates. PDF links open the bank's copy. CIBC has verified financial cells for all three quarters. Its consolidated management explanations are outside the reviewed evidence. [Official source review and provenance](reports/official-source-review.md)

If a publisher is temporarily unavailable, the downloader reports the affected files and continues with the other sources. Rerun it to try the missing reports again. If you already have an original PDF, place it under `data/pdfs/` at its manifest path and rerun the downloader to verify its hash before ingesting. Use the fictional corpus when you cannot retrieve the official reports.

TD's FY2025 Q3 net income comparison uses the loss reported in FY2024 Q3. The result shows the CAD 3,517 million improvement and leaves the percentage blank because the prior amount is negative.

### Check publisher editions

Use the read-only source check to compare each publisher's current PDF with the reviewed edition, even when the local copy is already present.

```powershell
uv run --locked python fixtures/download_official.py --check
```

The command returns JSON. `matches` means the publisher's SHA-256 equals the manifest hash. `changed` reports a different hash and calls for reviewing the edition before import. `unavailable` includes a network error or a response that fails the PDF size or header check. The command exits with status 1 when any source is changed or unavailable. It leaves the local PDFs, manifest and database intact.

### Try three queries

Open [Financial Document Explorer](http://127.0.0.1:5173) and select **Official reports** after importing the official corpus.

1. Set **Bank** to **All banks** and **Fiscal quarter** to **FY2025 Q2**. Select **Net income YoY**, then **Run question**. The table shows five comparisons. Select RBC's current amount to inspect its source cell and open the cited PDF page.
2. Set **Bank** to **RBC**, **Fiscal quarter** to **FY2025 Q3**, and **Compare with** to **FY2025 Q2**. Select **Net income across quarters** and run it. Select each amount in turn and use **Open PDF page** to see both original disclosures.
3. Keep **Bank** set to **RBC**. Select **Uncovered quarter** and run it. The evidence gap identifies the report needed for FY2026 Q4.

For a management explanation, try **How did management explain the change in reported net income for RBC in FY2025 Q2?** The question can also start with **What did management say drove the change in**. Both forms accept the same bank, metric and quarter as the management example. [Management search evaluation](reports/portfolio-evaluation.md#management-search-and-reranking)

### Ask in French

In the browser, set **Example language** to **Français** and select an example. The examples use the selected bank, fiscal quarter and comparison quarter. If the question field contains a draft you typed, switching the example language leaves it in place. [French example with PDF evidence](reports/french-examples.png)

You can also enter a French question directly in the browser, CLI or MCP tool. Select the official corpus for the examples below. Specify the bank, reported metric and fiscal quarter. Write the quarter as `T2 2025`, `T2 de l’exercice 2025` or `FY2025 Q2`. Separate bank names with commas or `et`.

| Question type | Example |
| --- | --- |
| Single figure | Quel était le résultat net déclaré pour RBC au T2 2025 ? |
| Year over year | Comment le bénéfice net déclaré a-t-il évolué sur un an pour RBC et la Banque Scotia au T2 2025 ? |
| Cross-quarter | Comment le bénéfice net déclaré a-t-il évolué pour RBC du T2 2025 au T3 2025 ? |
| Management explanation | Comment la direction a-t-elle expliqué la variation du bénéfice net déclaré pour la Banque de Montréal au T2 2025 ? |

The interface, response messages and PDF excerpts use English. French question templates use the same evidence checks and return the same calculation and citation fields as the English templates. [Bilingual evaluation](reports/portfolio-evaluation.md#english-and-french-query-parity)

### Compare different quarters

Select a **Fiscal quarter** and an earlier quarter under **Compare with**. Choose **Net income across quarters** or **Revenue across quarters**. Each amount links to the original report for its own quarter. The percentage is the change relative to the selected baseline and appears as **Change (%)**.

```powershell
uv run --locked python -m financial_agent ask --corpus official 'How did reported net income change for RBC from FY2025 Q2 to FY2025 Q3?'
```

The original-quarter reports supply the inputs. Matching indexed repeat disclosures are reconciled to the original citation. An indexed restatement or disagreement in amounts, currency, units or reporting basis blocks the affected bank's comparison. The evidence-gap card identifies the affected quarter or pair and links to the relevant PDF cells. An empty quarterly cell remains missing when a year-to-date amount is available. A zero or negative baseline keeps the absolute change. Cross-quarter calculation rows expose `comparison_type: "cross_quarter"` and `change_pct`. Year-over-year rows retain `yoy_pct`.

### Connect a local MCP client

Start and seed PostgreSQL with the existing setup steps. Configure your MCP host to launch `uv` with the arguments below and the project directory as the working directory. The MCP server uses standard input and output. It can query PostgreSQL directly when the browser and FastAPI server are closed. [MCP stdio client documentation](https://py.sdk.modelcontextprotocol.io/client/transports/#stdio)

```powershell
uv run --locked --extra mcp python -m financial_agent.mcp_server
```

| Tool | Arguments and result |
| --- | --- |
| `list_reports` | Pass `corpus` to list active reports and their dates and PDF links. |
| `ask_report` | Pass `question` and `corpus` to get the same calculations, citations and evidence gaps as the keyword and template API workflow. |
| `get_evidence` | Pass an `evidence_id` from the answer and the same `corpus` to verify its original page and field. |

Each tool defaults to `demo`. Use `official` after importing the 15 bank reports. Try `How did reported net income change for RBC from FY2025 Q2 to FY2025 Q3?`, then resolve either evidence ID from the answer. Official PDF links point to the bank website. Demo PDF links use routes relative to the local FastAPI server, so start that server when you want to open those pages in a browser.

### Windows without Docker

With Node.js and npm, start a disposable PostgreSQL-compatible PGlite database in a separate PowerShell terminal.

```powershell
$env:npm_config_cache = '.cache/npm-cache'
npm install --prefix .cache/pg-test --no-audit --no-fund @electric-sql/pglite@0.6.4 @electric-sql/pglite-pgvector@0.2.0 @electric-sql/pglite-socket@0.3.5
.cache/pg-test/node_modules/.bin/pglite-server.cmd --host=127.0.0.1 --port=55432 --extensions=@electric-sql/pglite-pgvector:vector
```

In the terminal running Python, set the connection string and start from `uv sync --locked` above. The database is in memory and requires another import after restart.

```powershell
$env:FINANCIAL_AGENT_DATABASE_URL = 'postgresql://postgres@127.0.0.1:55432/postgres?sslmode=disable'
```

## Sample comparison

For FY2025 Q2 compared with FY2024 Q2, both banks' quarterly reported net income appears on physical PDF page 1, printed page 4. Amounts are in CAD millions.

| Bank | Current | Prior | Change | YoY |
| --- | ---: | ---: | ---: | ---: |
| Maple Bank | 1,200 | 1,000 | +200.00 | +20.00% |
| Harbour Bank | 900 | 1,000 | -100.00 | -10.00% |

Export the original PDF for a citation in the revenue demo. The command prints a page-specific `pdf_uri` and returns physical page 2, printed page 5, with the Maple column header on physical page 1. Use a fresh output filename for each export.

```powershell
$question = 'How did total revenue change year over year for Maple Bank and Harbour Bank in FY2025 Q2?'
$reply = uv run --locked python -m financial_agent ask $question | ConvertFrom-Json
$id = $reply.claims[0].evidence_ids[0]
New-Item -ItemType Directory -Force .cache | Out-Null
uv run --locked python -m financial_agent evidence $id --output .cache/cited-report.pdf
```

Each answer has `status`, `claims`, `calculations`, `evidence`, `missing` and `mode`. Calculation rows identify the exact current and prior facts and their evidence. An unsupported quarter returns `insufficient_evidence` with the required periods and report for each bank. A partially covered request returns `partial`. Database or citation verification failures return `error`.

## Search and evaluation

The default mode uses PostgreSQL full-text search. Add the vector dependencies and download the pinned model once to compare the three modes. Omit `--download-model` for an offline rerun with cached files. If model loading fails, the CLI reports the keyword fallback and its reason.

```powershell
uv sync --locked --extra vector
uv run --locked --extra vector python -m financial_agent evaluate --suite portfolio --corpus all --mode all --download-model
```

The original portfolio suite has 30 source-checked questions with 12 reserved as a question holdout. Select `--split holdout` for that subset, or use `--corpus demo` when the official reports are unavailable. Use `--suite expanded --corpus official` for the separate 18-case five-bank benchmark. It adds cross-quarter comparisons, reports Recall@10 alongside Recall@5 and verifies both original report citations. All three tested modes reached 100% Recall@10 after filtering by fact period, passed 14/14 calculation questions and handled all five evidence gaps in this suite. The earlier paraphrase smoke test is available with `--suite smoke --corpus demo`. [Evaluation methodology, measurements and failures](reports/portfolio-evaluation.md)

The default generation mode uses verified templates. For optional extractive generation, configure `FINANCIAL_AGENT_MODEL_URL` with an OpenAI-compatible chat completions endpoint, `FINANCIAL_AGENT_MODEL_ID` and an API key if required. Run `ask --generation model` or specify `"generation": "model"` in the API. The model receives the cited management excerpt and can select an exact explanatory sentence. The workflow validates the selected sentence and keeps numerical claims grounded in verified table cells. Model evaluation is a manual `--generation model` run using an endpoint you have configured.

To compare both generation modes on the same labelled management cases, use `evaluate --suite portfolio --corpus all --mode keyword --management-only` and select `--generation template` or `--generation model`. The JSON reports source support, model requests, fallback rate, latency and provider-reported token usage. [Management generation evaluation](reports/portfolio-evaluation.md#management-generation-evaluation)

## Design and tests

- Ingestion stores immutable report versions and a content hash. An atomic pointer switch publishes a validated version. Page provenance includes cell and row locations, plus the page and rectangle of the original column header.
- Numerical answers filter consolidated reported quarterly facts before comparing fiscal periods, source, currency and units. A missing cell or unresolved restatement suspends that comparison. A zero or negative prior keeps the absolute change and explains why the percentage is unavailable.
- The local 384-dimensional model is Xenova/all-MiniLM-L6-v2, revision `751bff37182d3f1213fa05d7196b954e230abad9`. pgvector ranks filtered candidates by exact cosine distance for the fixture corpus. Reciprocal rank fusion combines vector and keyword ranks. Encodings are cached by model identity and exact text content.
- LangGraph orchestrates parsing, per-subquestion retrieval, one supplemental pass for missing management evidence, calculations, generation and PDF citation validation. The official parser targets verified regions of pinned editions. Cross-quarter reconciliation checks the facts indexed from those reviewed regions. Image-only reports with missing required facts are rejected. [OCR feasibility results](reports/ocr-evaluation.md) · [Implementation checklist](IMPLEMENT.md)
- The included Compose file configures PostgreSQL 17 and pgvector. A Windows verification run imported both corpora from a fresh volume and confirmed that recreating the database container preserved active reports and citations.

```powershell
$env:FINANCIAL_AGENT_TEST_DATABASE_URL = 'postgresql://financial_agent:local-demo@127.0.0.1:5432/financial_agent'
# For the PGlite setup, use $env:FINANCIAL_AGENT_DATABASE_URL instead.
uv run --locked --extra vector python -m pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check src fixtures tests
```

Database tests create isolated schemas and clean them up afterward. Without a test connection string, database tests are skipped. Run the vector evaluation command once to cache the embedding model. Official-corpus tests use the locally downloaded PDFs. The fixture CI job builds the frontend and checks all 15 fictional cases against their expected statuses, citations, calculations and evidence gaps.

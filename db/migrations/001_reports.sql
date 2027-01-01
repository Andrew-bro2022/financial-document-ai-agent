CREATE TABLE sources (
    id text PRIMARY KEY,
    active_document_id uuid
);

CREATE TABLE documents (
    id uuid PRIMARY KEY,
    source_id text NOT NULL REFERENCES sources(id),
    institution text NOT NULL,
    period text NOT NULL,
    quarter_end date NOT NULL,
    report_date date NOT NULL,
    title text NOT NULL,
    file_name text NOT NULL,
    sha256 text NOT NULL,
    parser_version text NOT NULL,
    page_count integer NOT NULL CHECK (page_count > 0),
    scan_pages integer[] NOT NULL,
    pdf bytea NOT NULL,
    UNIQUE (source_id, sha256, parser_version),
    UNIQUE (source_id, id)
);

ALTER TABLE sources ADD FOREIGN KEY (id, active_document_id)
    REFERENCES documents(source_id, id);

CREATE TABLE evidence (
    id uuid PRIMARY KEY,
    document_id uuid NOT NULL REFERENCES documents(id),
    page integer NOT NULL CHECK (page > 0),
    printed_page integer NOT NULL CHECK (printed_page > 0),
    kind text NOT NULL CHECK (kind IN ('table_cell', 'management')),
    metric text NOT NULL,
    basis text NOT NULL CHECK (basis IN ('reported', 'adjusted')),
    body text NOT NULL,
    location jsonb NOT NULL,
    search_text tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED,
    UNIQUE (document_id, id)
);

CREATE INDEX evidence_search_idx ON evidence USING gin(search_text);
CREATE INDEX documents_institution_period_idx ON documents (institution, period);
CREATE INDEX evidence_document_filter_idx ON evidence (document_id, basis, metric, kind);

CREATE TABLE facts (
    id uuid PRIMARY KEY,
    document_id uuid NOT NULL,
    evidence_id uuid NOT NULL UNIQUE,
    metric text NOT NULL,
    basis text NOT NULL,
    scope text NOT NULL,
    period text NOT NULL,
    period_window text NOT NULL CHECK (period_window IN ('quarter', 'ytd')),
    amount numeric,
    restated boolean NOT NULL,
    FOREIGN KEY (document_id, evidence_id) REFERENCES evidence(document_id, id),
    UNIQUE (document_id, metric, basis, scope, period, period_window)
);

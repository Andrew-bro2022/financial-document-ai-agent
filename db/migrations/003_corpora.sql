ALTER TABLE sources ADD COLUMN corpus text NOT NULL DEFAULT 'demo'
    CHECK (corpus IN ('demo', 'official'));
ALTER TABLE sources ADD COLUMN source_url text;
CREATE INDEX sources_corpus_idx ON sources (corpus, active_document_id);

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

CREATE TABLE embeddings (
    model_key text NOT NULL,
    content_hash text NOT NULL,
    embedding vector(384) NOT NULL,
    PRIMARY KEY (model_key, content_hash)
);

CREATE TABLE evidence_embeddings (
    evidence_id uuid NOT NULL REFERENCES evidence(id),
    model_key text NOT NULL,
    content_hash text NOT NULL,
    PRIMARY KEY (evidence_id, model_key),
    FOREIGN KEY (model_key, content_hash) REFERENCES embeddings(model_key, content_hash)
);

CREATE INDEX embeddings_cosine_idx ON embeddings USING hnsw (embedding vector_cosine_ops);

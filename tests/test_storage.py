import pymupdf
import pytest

from financial_agent.ingest import ParseError
from financial_agent.storage import import_report, migrate


def test_idempotency_and_rollback(db, demo_reports, database_error):
    migrate(db, vectors=False)
    migrate(db, vectors=False)
    source, original = demo_reports[0]
    assert import_report(db, source, original) == (True, True)
    assert import_report(db, source, original) == (False, False)

    def active():
        return db.execute("SELECT active_document_id FROM sources").fetchone()["active_document_id"]

    first = active()
    assert db.execute("SELECT count(*) AS n FROM facts").fetchone()["n"] == 12
    with pymupdf.open(stream=original) as parsed:
        parsed.delete_page(1)
        incomplete = parsed.tobytes()
    with pytest.raises(ParseError):
        import_report(db, source, incomplete)
    assert active() == first

    with pymupdf.open(stream=original) as parsed:
        parsed.set_metadata({"title": "Verified second file version"})
        updated = parsed.tobytes()

    # Force a write failure after the version has been staged, before activation.
    db.execute(
        """
        CREATE FUNCTION reject_facts() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'fixture write failed';
        END
        $$
        """
    )
    db.execute(
        "CREATE TRIGGER reject_facts BEFORE INSERT ON facts "
        "FOR EACH ROW EXECUTE FUNCTION reject_facts()"
    )
    with pytest.raises(database_error, match="fixture write failed"):
        import_report(db, source, updated)
    assert active() == first
    assert db.execute("SELECT count(*) AS n FROM documents").fetchone()["n"] == 1

    db.execute("DROP TRIGGER reject_facts ON facts")
    assert import_report(db, source, updated) == (True, True)
    assert active() != first
    assert db.execute("SELECT count(*) AS n FROM facts").fetchone()["n"] == 24
    assert import_report(db, source, original) == (False, True)
    assert active() == first

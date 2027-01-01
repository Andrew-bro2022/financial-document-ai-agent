import json
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from financial_agent.models import load_sources
from fixtures import download_official

REVIEWED = b"%PDF-1.7\nReviewed test payload\n%%EOF"
CHANGED = b"%PDF-1.7\nChanged test payload\n%%EOF"


def test_check_reports_publisher_drift_without_touching_local_files(tmp_path, monkeypatch, capsys):
    reviewed_hash = sha256(REVIEWED).hexdigest()
    sources = [replace(source, sha256=reviewed_hash) for source in load_sources("official")[:4]]
    matched, changed, failed, non_pdf = sources
    responses = {
        matched.url: REVIEWED,
        changed.url: CHANGED,
        non_pdf.url: b"<html>Temporarily unavailable</html>",
    }

    def open_url(url, *, timeout):
        assert timeout == 30
        if url == failed.url:
            raise TimeoutError("publisher timed out")
        return BytesIO(responses[url])

    monkeypatch.setattr(download_official, "ROOT", tmp_path)
    monkeypatch.setattr(download_official, "load_sources", lambda corpus: sources)
    monkeypatch.setattr(download_official, "urlopen", open_url)
    existing = tmp_path / "data/pdfs" / changed.file
    existing.parent.mkdir(parents=True)
    existing.write_bytes(REVIEWED)

    assert download_official.main(["--check"]) == 1
    results = json.loads(capsys.readouterr().out)
    assert [row["source_id"] for row in results] == [source.id for source in sources]
    expected_statuses = ["matches", "changed", "unavailable", "unavailable"]
    assert [row["status"] for row in results] == expected_statuses
    assert [row["observed_sha256"] for row in results] == [
        reviewed_hash,
        sha256(CHANGED).hexdigest(),
        None,
        None,
    ]
    assert all(row["expected_sha256"] == reviewed_hash for row in results)
    assert results[2]["detail"] == "publisher timed out"
    assert "PDF header" in results[3]["detail"]
    assert existing.read_bytes() == REVIEWED
    assert list(existing.parent.iterdir()) == [existing]


def test_check_succeeds_when_every_publisher_file_matches(tmp_path, monkeypatch, capsys):
    source = replace(load_sources("official")[0], sha256=sha256(REVIEWED).hexdigest())
    monkeypatch.setattr(download_official, "ROOT", tmp_path)
    monkeypatch.setattr(download_official, "load_sources", lambda corpus: [source])
    monkeypatch.setattr(download_official, "urlopen", lambda url, timeout: BytesIO(REVIEWED))

    assert download_official.main(["--check"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["status"] == "matches"
    assert list(tmp_path.iterdir()) == []


def test_download_rejects_changed_publisher_file(tmp_path, monkeypatch):
    source = replace(load_sources("official")[0], sha256=sha256(REVIEWED).hexdigest())
    monkeypatch.setattr(download_official, "ROOT", tmp_path)
    monkeypatch.setattr(download_official, "load_sources", lambda corpus: [source])
    monkeypatch.setattr(download_official, "urlopen", lambda url, timeout: BytesIO(CHANGED))

    with pytest.raises(ValueError, match="differs from the reviewed edition"):
        download_official.main([])
    assert list(tmp_path.iterdir()) == []

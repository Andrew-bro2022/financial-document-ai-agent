"""Download reviewed reports or compare publisher files to the source manifest."""

import argparse
import json
from hashlib import sha256
from http.client import HTTPException
from sys import stderr
from urllib.request import urlopen

from financial_agent.models import ROOT, Source, load_sources

MAX_PDF_BYTES = 32 * 1024 * 1024


def fetch_report(url: str) -> bytes:
    with urlopen(url, timeout=30) as response:
        payload = response.read(MAX_PDF_BYTES + 1)
    if len(payload) > MAX_PDF_BYTES:
        raise ValueError("The response exceeds the 32 MiB report size limit.")
    if not payload.startswith(b"%PDF-"):
        raise ValueError("The response does not start with a PDF header.")
    return payload


def check_source(source: Source) -> dict:
    result = {
        "source_id": source.id,
        "url": source.url,
        "expected_sha256": source.sha256,
    }
    try:
        payload = fetch_report(source.url)
    except (OSError, HTTPException, ValueError) as exc:
        return result | {"status": "unavailable", "observed_sha256": None, "detail": str(exc)}

    digest = sha256(payload).hexdigest()
    status = "matches" if digest == source.sha256 else "changed"
    return result | {"status": status, "observed_sha256": digest}


def download_reports(sources: list[Source]) -> None:
    unavailable = []
    for source in sources:
        destination = ROOT / "data/pdfs" / source.file
        if destination.is_file():
            if sha256(destination.read_bytes()).hexdigest() != source.sha256:
                raise ValueError(f"Existing file differs from the reviewed edition: {destination}")
            print(f"Verified {source.id}")
            continue
        try:
            payload = fetch_report(source.url)
        except (OSError, HTTPException, ValueError) as exc:
            print(f"Could not download {source.id} from {source.url}: {exc}", file=stderr)
            unavailable.append(source.id)
            continue
        if sha256(payload).hexdigest() != source.sha256:
            raise ValueError(f"The publisher's file differs from the reviewed edition: {source.id}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as pdf:
            pdf.write(payload)
        print(f"Downloaded and verified {source.id}")
    if unavailable:
        raise SystemExit(f"Rerun the downloader for: {', '.join(unavailable)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Check publisher PDFs without saving them."
    )
    args = parser.parse_args(argv)
    sources = load_sources("official")
    for source in sources:
        if not source.url or not source.sha256:
            raise ValueError(f"Official source is missing its URL or SHA-256: {source.id}")
    if args.check:
        results = [check_source(source) for source in sources]
        print(json.dumps(results, indent=2))
        return int(any(item["status"] != "matches" for item in results))

    download_reports(sources)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

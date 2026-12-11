import hashlib
import json
from datetime import UTC, datetime
from email.message import Message
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import pytest

from herbie import cli, wikipedia
from herbie.wikipedia import AcquisitionError, WikipediaClient

CONTACT = "https://example.org/maintainer"


@pytest.fixture
def article():
    return json.loads((Path(__file__).parent / "fixtures/article.json").read_text(encoding="utf-8"))


def response(payload):
    stream = BytesIO(json.dumps(payload).encode())
    stream.headers = Message()
    return stream


def http_error(status, retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return HTTPError(wikipedia.API, status, "fixture", headers, BytesIO())


@pytest.fixture
def http(monkeypatch):
    opener = Mock()
    pause = Mock()
    monkeypatch.setattr(wikipedia, "urlopen", opener)
    monkeypatch.setattr(wikipedia, "sleep", pause)
    return opener, pause


def test_fetch_and_provenance(http, article):
    opener, _ = http
    opener.return_value = response(article)
    doc = WikipediaClient(CONTACT, timeout=3).fetch("Alias & title")
    assert doc.document_id == "en.wikipedia.org:42"
    assert doc.title == "Fictional test article"
    assert doc.source_url == "https://en.wikipedia.org/?curid=42"
    assert doc.revision_id == 123
    assert (
        doc.revision_url == doc.attribution_url == "https://en.wikipedia.org/w/index.php?oldid=123"
    )
    assert doc.source_type == "wikipedia_article"
    assert doc.license == "CC BY-SA 4.0"
    assert doc.license_url.endswith("/by-sa/4.0/")
    assert "contributors" in doc.attribution
    assert datetime.fromisoformat(doc.retrieved_at).tzinfo == UTC
    assert doc.text == "Synthetic café text."
    assert doc.content_hash == hashlib.sha256(doc.text.encode("utf-8")).hexdigest()
    request = opener.call_args.args[0]
    assert "titles=Alias+%26+title" in request.full_url
    assert "maxlag=5" in request.full_url
    assert CONTACT in request.get_header("User-agent")
    assert opener.call_args.kwargs == {"timeout": 3}


@pytest.mark.parametrize("payload", [[], {}, {"query": {"pages": [None]}}])
def test_malformed_shape(http, payload):
    http[0].return_value = response(payload)
    with pytest.raises(AcquisitionError, match="Malformed"):
        WikipediaClient(CONTACT).fetch("Seed")


def test_invalid_json(http):
    stream = BytesIO(b"<html>")
    stream.headers = Message()
    http[0].return_value = stream
    with pytest.raises(AcquisitionError, match="Malformed JSON"):
        WikipediaClient(CONTACT).fetch("Seed")


@pytest.mark.parametrize("extract", ["  ", None])
def test_empty_text(http, article, extract):
    article["query"]["pages"][0]["extract"] = extract
    http[0].return_value = response(article)
    with pytest.raises(AcquisitionError, match="no usable text"):
        WikipediaClient(CONTACT).fetch("Seed")


def test_missing_revision_is_unknown(http, article):
    del article["query"]["pages"][0]["lastrevid"]
    http[0].return_value = response(article)
    doc = WikipediaClient(CONTACT).fetch("Seed")
    assert doc.revision_id is doc.revision_url is None
    assert doc.attribution_url == doc.source_url


def test_missing_identity_is_rejected(http, article):
    del article["query"]["pages"][0]["pageid"]
    http[0].return_value = response(article)
    with pytest.raises(AcquisitionError, match="identity metadata"):
        WikipediaClient(CONTACT).fetch("Seed")


def test_disambiguation_is_rejected(http, article):
    article["query"]["pages"][0]["pageprops"] = {"disambiguation": ""}
    http[0].return_value = response(article)
    with pytest.raises(AcquisitionError, match="disambiguation"):
        WikipediaClient(CONTACT).fetch("Seed")


def test_forbidden_is_terminal(http):
    opener, pause = http
    opener.side_effect = http_error(403)
    with pytest.raises(AcquisitionError, match="HTTP 403") as error:
        WikipediaClient(CONTACT).fetch("Seed")
    assert error.value.stop_batch
    assert opener.call_count == 1
    pause.assert_not_called()


def test_retry_after_and_recovery(http, article):
    opener, pause = http
    opener.side_effect = [http_error(429, "8"), response(article)]
    assert WikipediaClient(CONTACT).fetch("Seed").revision_id == 123
    pause.assert_called_once_with(8)


def test_long_retry_after_stops_batch(http):
    opener, pause = http
    opener.side_effect = http_error(429, "120")
    with pytest.raises(AcquisitionError, match="server requested") as error:
        WikipediaClient(CONTACT).fetch("Seed")
    assert error.value.stop_batch
    pause.assert_not_called()


def test_maxlag_uses_bounded_backoff(http, article):
    opener, pause = http
    opener.side_effect = [response({"error": {"code": "maxlag"}}), response(article)]
    assert WikipediaClient(CONTACT).fetch("Seed").revision_id == 123
    pause.assert_called_once_with(5)


def test_timeout_exhausts_retries(http):
    opener, pause = http
    opener.side_effect = URLError(TimeoutError())
    with pytest.raises(AcquisitionError, match="timed out"):
        WikipediaClient(CONTACT, retries=1).fetch("Seed")
    assert opener.call_count == 2
    pause.assert_called_once_with(5)


def test_cli_deduplicates_and_persists(tmp_path, capsys, http, article):
    opener, _ = http
    first = response(article)
    same_id = response(article)
    article["query"]["pages"][0]["pageid"] = 43
    same_text = response(article)
    opener.side_effect = [first, same_id, same_text]
    seeds = tmp_path / "seeds.txt"
    seeds.write_text("# seeds\nFirst\nFirst\nAlias\nCopy\n", encoding="utf-8")
    output = tmp_path / "new/snapshot.json"
    assert cli.main(["--seeds", str(seeds), "--output", str(output), "--contact", CONTACT]) == 0
    assert "1 documents; 2 duplicates; 0 failures; attempted 3/3" in capsys.readouterr().out
    snapshot = json.loads(output.read_text(encoding="utf-8"))
    assert snapshot["schema_version"] == 1
    assert len(snapshot["documents"]) == 1
    assert snapshot["documents"][0]["text"] == "Synthetic café text."
    assert list(output.parent.iterdir()) == [output]


def test_cli_keeps_previous_snapshot_when_batch_is_blocked(tmp_path, capsys, http):
    opener, _ = http
    opener.side_effect = http_error(429)
    seeds = tmp_path / "seeds.txt"
    seeds.write_text("First\nSecond\n", encoding="utf-8")
    output = tmp_path / "snapshot.json"
    output.write_text("previous", encoding="utf-8")
    args = ["--seeds", str(seeds), "--output", str(output), "--contact", CONTACT, "--retries", "0"]
    assert cli.main(args) == 1
    captured = capsys.readouterr()
    assert "HTTP 429" in captured.err
    assert "attempted 1/2" in captured.out
    assert output.read_text(encoding="utf-8") == "previous"


def test_cli_rejects_missing_contact(monkeypatch, capsys):
    monkeypatch.delenv("HERBIE_WIKIMEDIA_CONTACT", raising=False)
    with pytest.raises(SystemExit, match="2"):
        cli.main([])
    assert "contact" in capsys.readouterr().err


def test_atomic_replacement_failure_preserves_previous_file(tmp_path, monkeypatch):
    output = tmp_path / "snapshot.json"
    output.write_text("previous", encoding="utf-8")
    monkeypatch.setattr(Path, "replace", Mock(side_effect=PermissionError("fixture")))
    with pytest.raises(PermissionError):
        cli.save_snapshot(output, [])
    assert output.read_text(encoding="utf-8") == "previous"
    assert list(tmp_path.iterdir()) == [output]

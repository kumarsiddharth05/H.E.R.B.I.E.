from dataclasses import replace

import httpx
import pytest

from herbie.conversation import ConversationStore
from herbie.editorial_images import visual_subjects
from herbie.image_search import FIELDS, VisualSubject, public_url, rank, search
from herbie.query_resolution import resolve, with_marvel_registry


@pytest.mark.parametrize("provider", list(FIELDS))
def test_dimensions_and_only_one_provider_request(provider, tmp_path):
    key = "fixture-not-a-real-key"
    root, image, thumb, width, height = FIELDS[provider]
    calls = []
    events = []

    def reply(request):
        calls.append(request)
        return httpx.Response(
            200,
            headers={"X-Credits-Used": "1"},
            json={
                "meta": {"engine": "bing"},
                "credits": 2,
                root: [
                    {
                        "title": "Galactus Marvel Comics artwork",
                        "position": 1,
                        "link": "https://marvel.com/galactus?tracking=123",
                        image: "https://marvel.com/art.png",
                        thumb: "https://marvel.com/small.png",
                        width: 752,
                        height: 1108,
                    }
                ],
            },
        )

    def client(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(reply), **kwargs)

    ConversationStore(tmp_path / "chat.sqlite").initialize()
    subject = VisualSubject("Galactus", continuity="marvel_comics")
    args = (
        provider,
        key,
        subject,
        tmp_path / "chat.sqlite",
        True,
        lambda *args, **values: events.append((args, values)),
        client,
    )
    result = search(*args)
    assert (result[0].width, result[0].height) == (752, 1108)
    assert result[0].source_page_url == "https://marvel.com/galactus"
    assert result[0].engine == ("bing" if provider == "serpkite" else "google")
    assert (
        events[0][1]["credits_used"] == {"serpkite": "1", "serper": "2", "serpapi": None}[provider]
    )
    assert search(*args) == result and len(calls) == 1
    assert events[1][0][-1] == "cache_hit"
    assert rank(result[0], subject) > rank(
        replace(result[0], title="Galactus action figure"), subject
    )
    assert rank(replace(result[0], title="Galactus MCU cosplay"), subject) is None


@pytest.mark.parametrize(
    "value",
    [
        "http://marvel.com",
        "https://127.0.0.1",
        "https://127.0.0.0x1",
        "https://app.local",
        "https://marvel.com@10.0.0.1",
        "https://marvel.com/api_key/secret",
    ],
)
def test_unsafe_urls(value):
    assert public_url(value) is None


def test_quota_failure_is_sanitized_and_never_retried(tmp_path):
    events, calls = [], []

    def quota(request):
        calls.append(request)
        return httpx.Response(429, text="fixture-key")

    result = search(
        "serpapi",
        "fixture-key",
        VisualSubject("Galactus"),
        tmp_path / "chat.sqlite",
        False,
        lambda *args, **kwargs: events.append((args, kwargs)),
        lambda **kwargs: httpx.Client(transport=httpx.MockTransport(quota), **kwargs),
    )
    assert not result and len(calls) == 1
    assert events[0][0][-1] == "quota" and "fixture-key" not in str(events)


def test_unregistered_version_keeps_requested_armor_without_inventing_identity():
    names = with_marvel_registry({})
    question = "Show me Iron Man Mark 85 armor"
    _, subject = visual_subjects(question, resolve(question, names), None, names, [])[0]
    assert subject.entity_id is None and subject.continuity == "mcu"
    assert subject.detail == "Mark 85"


def test_identical_concurrent_subjects_share_the_same_lookup():
    from threading import Event

    from herbie.editorial_images import submit_lookup

    release = Event()
    key = object()

    def blocked():
        assert release.wait(2)
        return "once"

    first, reused = submit_lookup(key, blocked)
    try:
        second, shared = submit_lookup(key, blocked)
        assert first is second and shared and not reused
    finally:
        release.set()
    assert first.result(timeout=2) == "once"

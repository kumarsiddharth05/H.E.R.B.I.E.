import json

import httpx
import pytest

from herbie.conversation_markdown import split_followups
from herbie.llm import GenerationRequest, LLMError, Message
from herbie.llm_providers import GeminiProvider, GroqProvider


class SplitStream(httpx.SyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = False

    def __iter__(self):
        for chunk in self.chunks:
            for byte in chunk:
                yield bytes([byte])

    def close(self):
        self.closed = True


def frame(value):
    return ("data: " + json.dumps(value, ensure_ascii=False) + "\n\n").encode()


@pytest.mark.parametrize("gemini", [True, False])
def test_provider_sse_only_previews_visible_text(gemini):
    if gemini:
        frames = [
            frame(
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "PRIVATE", "thought": True},
                                    {"text": "Mjølnir [e"},
                                ]
                            }
                        }
                    ]
                }
            ),
            frame(
                {
                    "candidates": [
                        {"finishReason": "STOP", "content": {"parts": [{"text": "1]."}]}}
                    ],
                    "usageMetadata": {"totalTokenCount": 25},
                }
            ),
        ]
    else:
        frames = [
            frame({"choices": [{"delta": {"reasoning": "PRIVATE", "content": "Mjølnir [e"}}]}),
            frame(
                {
                    "choices": [{"delta": {"content": "1]."}, "finish_reason": "stop"}],
                    "usage": {"total_tokens": 25},
                }
            ),
            b"data: [DONE]\n\n",
        ]
    stream = SplitStream(frames)
    previews = []
    registrations = []
    calls = []

    def upstream(request):
        calls.append(request)
        assert (
            "streamGenerateContent" in request.url.path
            if gemini
            else json.loads(request.content)["stream"]
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=stream)

    with httpx.Client(transport=httpx.MockTransport(upstream)) as client:
        adapter = GeminiProvider(client, "fixture") if gemini else GroqProvider(client, "fixture")
        result = adapter.generate(
            "gemini-3.6-flash" if gemini else "openai/gpt-oss-120b",
            GenerationRequest(
                (Message("user", "Question"),),
                preview=previews.append,
                register_stream=registrations.append,
            ),
        )

    assert len(calls) == 1 and stream.closed
    assert previews == ["Mjølnir", "Mjølnir ."]
    assert result.content == "Mjølnir [e1]." and result.usage.total_tokens == 25
    assert callable(registrations[0]) and registrations[-1] is None


def test_interrupted_stream_does_not_return_a_completed_answer():
    stream = SplitStream([frame({"choices": [{"delta": {"content": "Partial answer"}}]})])
    previews = []
    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=stream,
        )
    )
    with httpx.Client(transport=transport) as client:
        with pytest.raises(LLMError, match="ended before completion"):
            GroqProvider(client, "fixture").generate(
                "openai/gpt-oss-120b",
                GenerationRequest((Message("user", "Question"),), preview=previews.append),
            )
    assert previews == ["Partial answer"] and stream.closed


def test_repeated_followup_delimiters_split_across_provider_events():
    pieces = [
        "Galactus began as Galan. [",
        "[fol",
        "lowup]",
        "]][[followup]]",
        " What happened to the previous cosmos?",
        "]] [[followup]] broken",
        "\n]]\nThe Celestials are a separate group.",
    ]
    frames = [frame({"choices": [{"delta": {"content": piece}}]}) for piece in pieces] + [
        frame({"choices": [{"finish_reason": "stop"}]}),
        b"data: [DONE]\n\n",
    ]
    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=SplitStream(frames),
        )
    )
    previews = []
    with httpx.Client(transport=transport) as client:
        result = GroqProvider(client, "fixture").generate(
            "openai/gpt-oss-120b",
            GenerationRequest((Message("user", "Question"),), preview=previews.append),
        )
    prose, suggestions = split_followups(result.content, ())
    assert prose == "Galactus began as Galan.\nThe Celestials are a separate group."
    assert suggestions == ["What happened to the previous cosmos?"]
    assert all("[" not in preview and "]" not in preview for preview in previews)
    assert previews[-1] == prose

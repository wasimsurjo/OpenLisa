"""Tests for the background `lisa listen` conversation handling."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from openjarvis.cli import listen_cmd


@pytest.fixture
def http(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Fake the server: replies "pong N" and remembers what was saved."""
    calls = SimpleNamespace(posts=[], puts=[])

    def post(url: str, **kwargs):
        calls.posts.append(kwargs["json"])
        reply = MagicMock()
        reply.json.return_value = {
            "choices": [{"message": {"content": f"pong {len(calls.posts)}"}}]
        }
        return reply

    def put(url: str, **kwargs):
        calls.puts.append((url, kwargs["json"]))

    monkeypatch.setattr(listen_cmd.httpx, "post", post)
    monkeypatch.setattr(listen_cmd.httpx, "put", put)
    return calls


def test_follow_up_carries_the_conversation(http: SimpleNamespace) -> None:
    chat = listen_cmd.SpokenChat("http://x", "m", {})

    assert chat.ask("first question") == "pong 1"
    assert chat.ask("second question") == "pong 2"

    sent = http.posts[1]["messages"]
    assert [(m["role"], m["content"]) for m in sent] == [
        ("user", "first question"),
        ("assistant", "pong 1"),
        ("user", "second question"),
    ]


def test_each_reply_is_saved_to_the_host_history(http: SimpleNamespace) -> None:
    chat = listen_cmd.SpokenChat("http://x", "m", {})
    chat.ask("what time is it")

    url, saved = http.puts[-1]

    assert url == f"http://x/v1/chat-history/{saved['id']}"
    assert saved["title"] == "what time is it"
    assert [m["role"] for m in saved["messages"]] == ["user", "assistant"]
    assert all({"id", "timestamp", "content"} <= m.keys() for m in saved["messages"])


def test_a_long_silence_starts_a_new_chat(
    http: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    chat = listen_cmd.SpokenChat("http://x", "m", {})
    chat.ask("morning chat")
    chat._chat["updatedAt"] -= (listen_cmd._NEW_CHAT_AFTER_SECONDS + 5) * 1000

    chat.ask("afternoon chat")

    assert len(http.posts[1]["messages"]) == 1
    assert http.puts[0][1]["id"] != http.puts[1][1]["id"]


def test_markdown_is_not_read_aloud() -> None:
    assert listen_cmd._MARKDOWN.sub("", "**Hi** `there` # you") == "Hi there  you"

"""Tests for host-side chat history."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.server import chat_history_routes


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(chat_history_routes, "_db_path", lambda: tmp_path / "chats.db")
    app = FastAPI()
    app.include_router(chat_history_routes.router)
    return TestClient(app)


def _chat(chat_id: str = "abc", updated: int = 10, text: str = "hi") -> dict:
    return {
        "id": chat_id,
        "title": "Test",
        "createdAt": 1,
        "updatedAt": updated,
        "model": "m",
        "messages": [{"id": "1", "role": "user", "content": text, "timestamp": 1}],
    }


def test_round_trip_keeps_every_field(client: TestClient) -> None:
    assert client.put("/v1/chat-history/abc", json=_chat()).json() == {"stored": True}

    data = client.get("/v1/chat-history").json()

    assert data["conversations"] == [_chat()]
    assert data["deleted"] == []


def test_older_copy_does_not_overwrite_newer(client: TestClient) -> None:
    client.put("/v1/chat-history/abc", json=_chat(updated=20, text="new"))

    reply = client.put("/v1/chat-history/abc", json=_chat(updated=10, text="old"))

    assert reply.json() == {"stored": False}
    kept = client.get("/v1/chat-history").json()["conversations"][0]
    assert kept["messages"][0]["content"] == "new"


def test_deleted_chat_stays_deleted(client: TestClient) -> None:
    client.put("/v1/chat-history/abc", json=_chat())
    client.delete("/v1/chat-history/abc")

    reply = client.put("/v1/chat-history/abc", json=_chat(updated=99))

    assert reply.json() == {"stored": False}
    data = client.get("/v1/chat-history").json()
    assert data == {"conversations": [], "deleted": ["abc"]}


def test_rejects_bad_ids_and_mismatches(client: TestClient) -> None:
    assert client.put("/v1/chat-history/abc", json=_chat("other")).status_code == 422
    assert client.delete("/v1/chat-history/a.b").status_code == 422
    assert (
        client.put("/v1/chat-history/bad id", json=_chat("bad id")).status_code == 422
    )

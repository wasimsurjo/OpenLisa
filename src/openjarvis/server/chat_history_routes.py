"""Chat history kept on the host, so every browser sees the same conversations.

The interface still works from its own browser storage; it syncs each chat to
these routes. Conflicts resolve to the most recently updated copy, and deleted
chats leave a marker so another device cannot bring them back.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from openjarvis.core.paths import get_config_dir
from openjarvis.security.file_utils import secure_create

router = APIRouter(prefix="/v1/chat-history", tags=["chat-history"])

_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MAX_CHAT_BYTES = 8_000_000
_lock = threading.Lock()


def _db_path() -> Path:
    return get_config_dir() / "chat_history.db"


def _connect() -> sqlite3.Connection:
    path = secure_create(_db_path())
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE IF NOT EXISTS chats ("
        "id TEXT PRIMARY KEY, updated_at INTEGER NOT NULL, "
        "deleted INTEGER NOT NULL DEFAULT 0, body TEXT NOT NULL DEFAULT '')"
    )
    return db


def _checked_id(chat_id: str) -> str:
    if not _ID.match(chat_id):
        raise HTTPException(status_code=422, detail="Invalid chat id")
    return chat_id


class ChatBody(BaseModel):
    """A conversation as the interface stores it (id, title, messages, ...)."""

    id: str
    updatedAt: int
    model_config = {"extra": "allow"}


@router.get("")
def list_chats() -> dict[str, Any]:
    """Return every saved chat and the ids of deleted ones."""
    with _lock, closing(_connect()) as db:
        rows = db.execute("SELECT id, deleted, body FROM chats").fetchall()
    return {
        "conversations": [json.loads(body) for _, deleted, body in rows if not deleted],
        "deleted": [chat_id for chat_id, deleted, _ in rows if deleted],
    }


@router.put("/{chat_id}")
def save_chat(chat_id: str, chat: ChatBody) -> dict[str, Any]:
    """Store a chat unless the host already holds a newer copy or a delete."""
    _checked_id(chat_id)
    if chat.id != chat_id:
        raise HTTPException(status_code=422, detail="Chat id does not match URL")
    body = chat.model_dump_json()
    if len(body.encode("utf-8")) > _MAX_CHAT_BYTES:
        raise HTTPException(status_code=413, detail="Chat is too large to store")
    with _lock, closing(_connect()) as db:
        row = db.execute(
            "SELECT updated_at, deleted FROM chats WHERE id = ?", (chat_id,)
        ).fetchone()
        stored = row is None or (not row[1] and chat.updatedAt >= row[0])
        if stored:
            db.execute(
                "INSERT OR REPLACE INTO chats (id, updated_at, deleted, body) "
                "VALUES (?, ?, 0, ?)",
                (chat_id, chat.updatedAt, body),
            )
            db.commit()
    return {"stored": stored}


@router.delete("/{chat_id}")
def delete_chat(chat_id: str) -> dict[str, bool]:
    """Delete a chat, keeping a marker so other devices drop it too."""
    _checked_id(chat_id)
    with _lock, closing(_connect()) as db:
        db.execute(
            "INSERT OR REPLACE INTO chats (id, updated_at, deleted, body) "
            "VALUES (?, 0, 1, '')",
            (chat_id,),
        )
        db.commit()
    return {"deleted": True}

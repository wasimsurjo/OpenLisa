"""``lisa listen`` -- say "Hi Lisa" any time, with no terminal left open.

Runs the wake word loop against the local Lisa server, speaks the replies, and
saves each spoken chat to the host's chat history so it also appears in the
browser and on a phone. Output goes to ``~/.openjarvis/listen.log``.
"""

from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import click
import httpx
from rich.console import Console

from openjarvis.cli._voice_chat import VOICE_EXIT, VoiceSession, speak
from openjarvis.cli._wake_word import STOP_LISTENING, listen_for_wake
from openjarvis.core.config import load_config
from openjarvis.core.paths import get_config_dir

_NEW_CHAT_AFTER_SECONDS = 10 * 60
_MAX_LOG_BYTES = 1_000_000
_MAX_CONSECUTIVE_ERRORS = 5
_SERVER_START_TIMEOUT = 150.0
_MARKDOWN = re.compile(r"[*_`#>]+")


def _api_headers() -> dict[str, str]:
    """Bearer header when the server is key-protected."""
    key = os.environ.get("OPENJARVIS_API_KEY", "")
    if not key:
        try:
            key = load_config().server.auth.api_key  # type: ignore[attr-defined]
        except Exception:
            key = ""
    return {"Authorization": f"Bearer {key}"} if key else {}


def _healthy(base: str) -> bool:
    try:
        return httpx.get(f"{base}/health", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def _ensure_server(base: str, port: int, console: Console) -> bool:
    """Start the Lisa server if it is not already answering."""
    if _healthy(base):
        return True
    console.print("Starting the Lisa server…")
    python = Path(sys.executable).with_name("python.exe")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        [str(python if python.exists() else sys.executable)]
        + ["-m", "openjarvis.cli", "start", "--port", str(port)],
        creationflags=flags,
        check=False,
    )
    deadline = time.monotonic() + _SERVER_START_TIMEOUT
    while time.monotonic() < deadline:
        if _healthy(base):
            return True
        time.sleep(2)
    return False


class SpokenChat:
    """The current voice conversation, kept on the host as an ordinary chat."""

    def __init__(self, base: str, model: str, headers: dict[str, str]) -> None:
        self._base = base
        self._model = model
        self._headers = headers
        self._chat: dict[str, Any] | None = None

    @staticmethod
    def _id() -> str:
        return f"voice-{secrets.token_hex(6)}"

    def _message(self, role: str, content: str) -> dict[str, Any]:
        return {
            "id": self._id(),
            "role": role,
            "content": content,
            "timestamp": int(time.time() * 1000),
        }

    def _current(self, text: str) -> dict[str, Any]:
        now = int(time.time() * 1000)
        stale = (
            self._chat is None
            or now - self._chat["updatedAt"] > _NEW_CHAT_AFTER_SECONDS * 1000
        )
        if stale:
            self._chat = {
                "id": self._id(),
                "title": text[:50] + ("..." if len(text) > 50 else ""),
                "createdAt": now,
                "updatedAt": now,
                "model": self._model,
                "messages": [],
            }
        assert self._chat is not None
        return self._chat

    def ask(self, text: str) -> str:
        """Send *text* with the conversation so far; return Lisa's reply."""
        chat = self._current(text)
        chat["messages"].append(self._message("user", text))
        reply = httpx.post(
            f"{self._base}/v1/chat/completions",
            headers=self._headers,
            json={
                "model": self._model,
                "stream": False,
                "messages": [
                    {"role": m["role"], "content": m["content"]}
                    for m in chat["messages"]
                ],
            },
            timeout=180,
        )
        reply.raise_for_status()
        content = (reply.json()["choices"][0]["message"].get("content") or "").strip()
        chat["messages"].append(self._message("assistant", content))
        chat["updatedAt"] = int(time.time() * 1000)
        self._save(chat)
        return content

    def _save(self, chat: dict[str, Any]) -> None:
        try:
            httpx.put(
                f"{self._base}/v1/chat-history/{chat['id']}",
                headers=self._headers,
                json=chat,
                timeout=10,
            )
        except httpx.HTTPError:
            pass  # speaking still works; the chat just is not shared


def _claim_pid_file(path: Path) -> bool:
    """Record this process, unless another listener is already running."""
    import psutil

    try:
        other = int(path.read_text().strip())
        if other != os.getpid() and "listen" in " ".join(
            psutil.Process(other).cmdline()
        ):
            return False
    except (OSError, ValueError, psutil.Error):
        pass
    path.write_text(str(os.getpid()))
    return True


@click.command()
@click.option("--port", default=8000, show_default=True, help="Lisa server port.")
def listen(port: int) -> None:
    """Listen for "Hi Lisa" in the background and answer out loud."""
    config_dir = get_config_dir()
    log_path = config_dir / "listen.log"
    if log_path.exists() and log_path.stat().st_size > _MAX_LOG_BYTES:
        log_path.unlink()
    log = open(log_path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    # Without a window (pythonw) there is no stdout, and Rich would fail on it.
    sys.stdout = sys.stderr = log
    console = Console(file=log, force_terminal=False, width=100)

    pid_file = config_dir / "listen.pid"
    if not _claim_pid_file(pid_file):
        console.print("Lisa is already listening; not starting a second copy.")
        return

    base = f"http://127.0.0.1:{port}"
    console.print(f"[{time.strftime('%F %T')}] Lisa listener starting")
    try:
        if not _ensure_server(base, port, console):
            console.print("The Lisa server did not start; giving up.")
            sys.exit(1)

        config = load_config()
        chat = SpokenChat(base, config.intelligence.default_model, _api_headers())
        session = VoiceSession(config)
        session.warm_up()

        errors = 0
        while True:
            heard = listen_for_wake(console, session, show_heard=False)
            if heard is STOP_LISTENING:
                console.print("Stopped by voice command.")
                return
            if heard is VOICE_EXIT:
                errors += 1
                if errors >= _MAX_CONSECUTIVE_ERRORS:
                    console.print("Too many voice errors; giving up.")
                    sys.exit(1)
                time.sleep(10)
                continue
            if not isinstance(heard, str):
                continue
            errors = 0
            try:
                reply = chat.ask(heard)
            except (httpx.HTTPError, KeyError, ValueError) as exc:
                console.print(f"[red]Could not get a reply: {exc}[/red]")
                continue
            console.print(f"Lisa: {reply}")
            if reply:
                speak(_MARKDOWN.sub("", reply), console, session)
    except KeyboardInterrupt:
        pass
    finally:
        pid_file.unlink(missing_ok=True)
        console.print("Lisa listener stopped")

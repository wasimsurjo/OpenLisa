"""Kokoro TTS through ONNX Runtime: local, CPU-only, and without PyTorch.

Uses the ``kokoro-v1.0.onnx`` and ``voices-v1.0.bin`` model files, looked up in
``KOKORO_MODEL_DIR`` or else ``$HF_HOME/kokoro-onnx``. Nothing is downloaded.
"""

from __future__ import annotations

import io
import os
import threading
from importlib.util import find_spec
from pathlib import Path
from typing import Any, List, Optional

from openjarvis.core.registry import TTSRegistry
from openjarvis.speech.tts import TTSBackend, TTSResult

_DEFAULT_VOICE_ID = "bf_emma"
_ASSETS = ("kokoro-v1.0.onnx", "voices-v1.0.bin")


def _model_dir() -> Optional[Path]:
    """Return the folder holding both model files, if one is configured."""
    configured = os.environ.get("KOKORO_MODEL_DIR")
    hf_home = os.environ.get("HF_HOME")
    if configured:
        folder = Path(configured)
    elif hf_home:
        folder = Path(hf_home) / "kokoro-onnx"
    else:
        return None
    return folder if all((folder / name).is_file() for name in _ASSETS) else None


@TTSRegistry.register("kokoro_onnx")
class KokoroOnnxTTSBackend(TTSBackend):
    """Kokoro voices served by the ``kokoro-onnx`` package."""

    backend_id = "kokoro_onnx"

    def __init__(self) -> None:
        self._model: Any = None
        self._lock = threading.Lock()

    def _ensure_model(self) -> Any:
        if self._model is None:
            folder = _model_dir()
            if folder is None:
                raise RuntimeError(
                    f"Kokoro model files {' and '.join(_ASSETS)} not found. "
                    "Set KOKORO_MODEL_DIR to the folder that holds them."
                )
            from kokoro_onnx import Kokoro

            self._model = Kokoro(*(str(folder / name) for name in _ASSETS))
        return self._model

    def synthesize(
        self,
        text: str,
        *,
        voice_id: str = _DEFAULT_VOICE_ID,
        speed: float = 1.0,
        output_format: str = "wav",
    ) -> TTSResult:
        import soundfile as sf

        voice_id = voice_id or _DEFAULT_VOICE_ID
        # Voice IDs start with the accent: "b" is British, "a" American.
        lang = "en-gb" if voice_id.startswith("b") else "en-us"
        with self._lock:
            samples, rate = self._ensure_model().create(
                text, voice=voice_id, speed=speed, lang=lang
            )
        buf = io.BytesIO()
        sf.write(buf, samples, rate, format=output_format.upper())
        return TTSResult(
            audio=buf.getvalue(),
            format=output_format,
            voice_id=voice_id,
            sample_rate=rate,
            duration_seconds=len(samples) / rate,
            metadata={"backend": "kokoro_onnx"},
        )

    def available_voices(self) -> List[str]:
        folder = _model_dir()
        if folder is None:
            return []
        with self._lock:
            return list(self._ensure_model().get_voices())

    def health(self) -> bool:
        return find_spec("kokoro_onnx") is not None and _model_dir() is not None

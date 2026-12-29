"""Offline speech recognition for short, in-memory assistant recordings."""

import json
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from anyio import CapacityLimiter, to_thread

from backend.app.config import get_settings

if TYPE_CHECKING:
    from vosk import Model

VoiceLanguage = Literal["en-IN", "hi-IN"]
MODEL_FOLDERS: dict[VoiceLanguage, str] = {
    "en-IN": "vosk-model-small-en-in-0.4",
    "hi-IN": "vosk-model-small-hi-0.22",
}
SAMPLE_RATE = 16_000
MAX_PCM_BYTES = SAMPLE_RATE * 2 * 12
_workers = CapacityLimiter(1)


class VoiceUnavailableError(Exception):
    """The language model could not be used."""


def voice_models() -> dict[VoiceLanguage, Path]:
    directory = get_settings().assistant_voice_model_dir
    if not directory or find_spec("vosk") is None:
        return {}
    root = Path(directory)
    return {
        language: model
        for language, folder in MODEL_FOLDERS.items()
        if (model := root / folder).joinpath("am", "final.mdl").is_file()
        and model.joinpath("conf", "model.conf").is_file()
    }


@lru_cache(maxsize=2)
def _load_model(path: Path) -> "Model":
    try:
        from vosk import Model, SetLogLevel

        SetLogLevel(-1)
        return Model(model_path=str(path))
    except Exception as exc:
        # Vosk raises a plain Exception when a model cannot be loaded.
        raise VoiceUnavailableError from exc


def _transcribe(path: Path, pcm: bytes) -> str:
    model = _load_model(path)
    from vosk import KaldiRecognizer

    recognizer = KaldiRecognizer(model, SAMPLE_RATE)
    segments: list[str] = []
    for offset in range(0, len(pcm), 8_000):
        if recognizer.AcceptWaveform(pcm[offset:offset + 8_000]):
            segments.append(json.loads(recognizer.Result()).get("text", ""))
    segments.append(json.loads(recognizer.FinalResult()).get("text", ""))
    return " ".join(segment for segment in segments if segment).strip()[:320]


async def transcribe(path: Path, pcm: bytes) -> str:
    return await to_thread.run_sync(_transcribe, path, pcm, limiter=_workers)

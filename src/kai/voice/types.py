import importlib.util
import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class VoiceState(str, Enum):
    DISABLED = "disabled"
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"


@dataclass(frozen=True)
class VoiceConfig:
    wake_word: str = "hey_jarvis"
    wake_word_model_path: Path | None = None
    wake_threshold: float = 0.5
    whisper_model: str = "base.en"
    piper_voice_path: Path | None = None
    sample_rate: int = 16000
    silence_timeout_s: float = 1.2
    max_utterance_s: float = 15.0

    @classmethod
    def from_env(cls) -> "VoiceConfig":
        wake_model = os.getenv("KAI_WAKE_WORD_MODEL", "").strip()
        piper_voice = os.getenv("KAI_PIPER_VOICE_PATH", "").strip()
        return cls(
            wake_word=os.getenv("KAI_WAKE_WORD", "hey_jarvis").strip()
            or "hey_jarvis",
            wake_word_model_path=Path(wake_model).expanduser()
            if wake_model
            else None,
            whisper_model=os.getenv("KAI_WHISPER_MODEL", "base.en").strip()
            or "base.en",
            piper_voice_path=Path(piper_voice).expanduser()
            if piper_voice
            else None,
        )


def missing_voice_packages() -> list[str]:
    """Return names of optional voice packages that are not installed."""
    required = {
        "faster_whisper": "faster-whisper",
        "numpy": "numpy",
        "openwakeword": "openwakeword",
        "piper": "piper-tts",
        "sounddevice": "sounddevice",
    }
    return [
        pkg_name
        for module_name, pkg_name in required.items()
        if importlib.util.find_spec(module_name) is None
    ]

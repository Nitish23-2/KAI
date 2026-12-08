from pathlib import Path
from typing import Any, Protocol


class WakeWordDetector(Protocol):
    def detect(self, audio_frame: Any) -> bool: ...
    def reset(self) -> None: ...


class OpenWakeWordDetector:
    """Lightweight CPU wake-word detector backed by openWakeWord."""

    def __init__(
        self,
        wake_word: str = "hey_jarvis",
        model_path: Path | None = None,
        threshold: float = 0.5,
    ) -> None:
        self.wake_word = wake_word
        self.model_path = model_path
        self.threshold = threshold
        self._model: Any = None

    def _ensure_model(self) -> Any:
        if self._model is None:
            from openwakeword.model import Model

            if self.model_path is not None:
                self._model = Model(wakeword_models=[str(self.model_path)])
            else:
                self._model = Model(wakeword_models=[self.wake_word])
        return self._model

    def detect(self, audio_frame: Any) -> bool:
        model = self._ensure_model()
        prediction = model.predict(audio_frame)
        return any(float(score) >= self.threshold for score in prediction.values())

    def reset(self) -> None:
        if self._model is not None and hasattr(self._model, "reset"):
            self._model.reset()


def is_stop_command(transcript: str) -> bool:
    """Check whether a spoken utterance is an immediate barge-in stop command."""
    normalized = " ".join(transcript.casefold().split()).strip(".,!?")
    return normalized in {"stop", "cancel", "quiet", "shut up", "stop speaking"}

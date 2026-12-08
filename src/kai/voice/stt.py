from typing import Any, Protocol


class SpeechToText(Protocol):
    def transcribe(self, audio_pcm: Any, sample_rate: int = 16000) -> str: ...


class FasterWhisperSTT:
    """CPU-friendly local speech-to-text backed by faster-whisper."""

    def __init__(self, model_size: str = "base.en") -> None:
        self.model_size = model_size
        self._model: Any = None

    def _ensure_model(self) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_size, device="cpu", compute_type="int8"
            )
        return self._model

    def transcribe(self, audio_pcm: Any, sample_rate: int = 16000) -> str:
        import numpy as np

        audio = np.asarray(audio_pcm, dtype=np.float32)
        if audio.size == 0:
            return ""
        if audio.max() > 1.0 or audio.min() < -1.0:
            audio = audio / 32768.0
        model = self._ensure_model()
        segments, _ = model.transcribe(audio, vad_filter=True)
        return " ".join(segment.text.strip() for segment in segments).strip()

import re
import threading
from pathlib import Path
from typing import Any, Protocol


class TextToSpeech(Protocol):
    def speak(self, text: str) -> None: ...
    def stop(self) -> None: ...


class SentenceBuffer:
    """Split streaming token deltas into speakable sentences."""

    _BOUNDARY = re.compile(r"(?<=[.!?])\s+")

    def __init__(self) -> None:
        self._buffer = ""

    def push(self, delta: str) -> list[str]:
        self._buffer += delta
        parts = self._BOUNDARY.split(self._buffer)
        if len(parts) <= 1:
            return []
        self._buffer = parts[-1]
        return [part.strip() for part in parts[:-1] if part.strip()]

    def flush(self) -> str:
        remaining = self._buffer.strip()
        self._buffer = ""
        return remaining


class PiperTTS:
    """Local interruptible CPU text-to-speech using Piper and sounddevice."""

    def __init__(self, voice_model_path: Path | None = None) -> None:
        self.voice_model_path = voice_model_path
        self._voice: Any = None
        self._stop_event = threading.Event()

    def _ensure_voice(self) -> Any:
        if self._voice is None:
            if self.voice_model_path is None:
                raise RuntimeError(
                    "KAI_PIPER_VOICE_PATH is not set to a Piper .onnx model."
                )
            from piper.voice import PiperVoice

            self._voice = PiperVoice.load(str(self.voice_model_path))
        return self._voice

    def stop(self) -> None:
        self._stop_event.set()
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass

    def speak(self, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        self._stop_event.clear()
        voice = self._ensure_voice()
        import numpy as np
        import sounddevice as sd

        chunks: list[Any] = []
        sample_rate = getattr(voice.config, "sample_rate", 22050)
        for audio_chunk in voice.synthesize(cleaned):
            if self._stop_event.is_set():
                return
            audio_bytes = getattr(audio_chunk, "audio_int16_bytes", audio_chunk)
            if isinstance(audio_bytes, (bytes, bytearray)):
                chunks.append(np.frombuffer(audio_bytes, dtype=np.int16))
        if not chunks or self._stop_event.is_set():
            return
        waveform = np.concatenate(chunks)
        sd.play(waveform, samplerate=sample_rate)
        while sd.get_stream().active:
            if self._stop_event.wait(0.05):
                sd.stop()
                return

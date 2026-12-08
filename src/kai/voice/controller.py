import asyncio
import logging
import threading
from typing import Any, Awaitable, Callable

from kai.voice.stt import FasterWhisperSTT, SpeechToText
from kai.voice.tts import PiperTTS, TextToSpeech
from kai.voice.types import VoiceConfig, VoiceState, missing_voice_packages
from kai.voice.wake_word import OpenWakeWordDetector, WakeWordDetector, is_stop_command

logger = logging.getLogger(__name__)
StateCallback = Callable[[VoiceState], Awaitable[None] | None]
TranscriptCallback = Callable[[str], Awaitable[None] | None]


class VoiceController:
    """Coordinates wake-word listening, STT, and interruptible TTS."""

    def __init__(
        self,
        config: VoiceConfig | None = None,
        *,
        stt: SpeechToText | None = None,
        tts: TextToSpeech | None = None,
        wake_detector: WakeWordDetector | None = None,
        on_state: StateCallback | None = None,
        on_transcript: TranscriptCallback | None = None,
    ) -> None:
        self.config = config or VoiceConfig.from_env()
        self.stt: SpeechToText = stt or FasterWhisperSTT(self.config.whisper_model)
        self.tts: TextToSpeech = tts or PiperTTS(self.config.piper_voice_path)
        self.wake_detector: WakeWordDetector = (
            wake_detector
            or OpenWakeWordDetector(
                self.config.wake_word,
                self.config.wake_word_model_path,
                self.config.wake_threshold,
            )
        )
        self.on_state = on_state
        self.on_transcript = on_transcript
        self.state: VoiceState = VoiceState.DISABLED
        self._enabled = False
        self._listen_now = threading.Event()
        self._stop_loop = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def status(self) -> dict[str, Any]:
        missing = missing_voice_packages()
        return {
            "enabled": self._enabled,
            "state": self.state.value,
            "available": len(missing) == 0,
            "missing_packages": missing,
            "wake_word": self.config.wake_word,
        }

    def _set_state(self, new_state: VoiceState) -> None:
        if self.state is new_state:
            return
        self.state = new_state
        if self.on_state is None:
            return
        if self._loop is not None and self._loop.is_running():
            async def notify() -> None:
                res = self.on_state(new_state)
                if asyncio.iscoroutine(res):
                    await res

            asyncio.run_coroutine_threadsafe(notify(), self._loop)
        else:
            res = self.on_state(new_state)
            if asyncio.iscoroutine(res):
                res.close()

    def start(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        if self._enabled:
            return
        missing = missing_voice_packages()
        if missing:
            raise RuntimeError(
                "Missing optional voice packages: "
                + ", ".join(missing)
                + ". Install with `pip install -e .[voice]`."
            )
        self._loop = loop
        self._enabled = True
        self._stop_loop.clear()
        self._set_state(VoiceState.IDLE)
        self._thread = threading.Thread(
            target=self._audio_loop, name="kai-voice-loop", daemon=True
        )
        self._thread.start()

    def disable(self) -> None:
        self._enabled = False
        self._stop_loop.set()
        self.tts.stop()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._set_state(VoiceState.DISABLED)

    def trigger_listen(self) -> None:
        if not self._enabled:
            raise RuntimeError("Voice mode is not enabled.")
        self.tts.stop()
        self._listen_now.set()

    def interrupt(self) -> None:
        self.tts.stop()
        if self._enabled:
            self._set_state(VoiceState.IDLE)

    def speak_text(self, text: str) -> None:
        if not self._enabled or not text.strip():
            return
        self._set_state(VoiceState.SPEAKING)
        try:
            self.tts.speak(text)
        except Exception as exc:
            logger.error("TTS playback failed (%s)", type(exc).__name__)
        finally:
            if self._enabled and self.state is VoiceState.SPEAKING:
                self._set_state(VoiceState.IDLE)

    def process_utterance(self, audio_pcm: Any) -> str:
        """Transcribe an audio buffer and dispatch non-stop transcripts."""
        self._set_state(VoiceState.THINKING)
        transcript = self.stt.transcribe(audio_pcm, self.config.sample_rate)
        if not transcript:
            if self._enabled:
                self._set_state(VoiceState.IDLE)
            return ""
        if is_stop_command(transcript):
            self.interrupt()
            return ""
        if self.on_transcript is not None:
            if self._loop is not None and self._loop.is_running():
                async def dispatch() -> None:
                    res = self.on_transcript(transcript)
                    if asyncio.iscoroutine(res):
                        await res

                asyncio.run_coroutine_threadsafe(dispatch(), self._loop)
            else:
                res = self.on_transcript(transcript)
                if asyncio.iscoroutine(res):
                    res.close()
        return transcript

    def _audio_loop(self) -> None:
        import numpy as np
        import sounddevice as sd

        frame_samples = int(self.config.sample_rate * 0.08)  # 80 ms frames
        silence_frames_limit = max(
            1, int(self.config.silence_timeout_s / 0.08)
        )
        max_frames = max(1, int(self.config.max_utterance_s / 0.08))

        try:
            with sd.InputStream(
                samplerate=self.config.sample_rate,
                channels=1,
                dtype="int16",
                blocksize=frame_samples,
            ) as stream:
                while not self._stop_loop.is_set():
                    frame, _ = stream.read(frame_samples)
                    mono = frame.reshape(-1)
                    if self._listen_now.is_set() or self.wake_detector.detect(mono):
                        self._listen_now.clear()
                        self.wake_detector.reset()
                        self._set_state(VoiceState.LISTENING)
                        recorded: list[Any] = []
                        silent_frames = 0
                        for _ in range(max_frames):
                            if self._stop_loop.is_set():
                                return
                            chunk, _ = stream.read(frame_samples)
                            chunk_mono = chunk.reshape(-1)
                            recorded.append(chunk_mono.copy())
                            rms = float(np.sqrt(np.mean(chunk_mono.astype(np.float32) ** 2)))
                            if rms < 350.0:
                                silent_frames += 1
                            else:
                                silent_frames = 0
                            if silent_frames >= silence_frames_limit and len(recorded) > 5:
                                break
                        if recorded:
                            self.process_utterance(np.concatenate(recorded))
        except Exception as exc:
            logger.error("Voice input loop stopped (%s)", type(exc).__name__)
            self._enabled = False
            self._set_state(VoiceState.DISABLED)

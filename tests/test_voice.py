from fastapi.testclient import TestClient

from kai.config import Settings
from kai.interfaces.server import create_app
from kai.voice.controller import VoiceController
from kai.voice.tts import SentenceBuffer
from kai.voice.types import VoiceConfig, VoiceState
from kai.voice.wake_word import is_stop_command


class FakeSTT:
    def __init__(self, text: str) -> None:
        self.text = text

    def transcribe(self, audio_pcm, sample_rate: int = 16000) -> str:
        return self.text


class FakeTTS:
    def __init__(self) -> None:
        self.spoken: list[str] = []
        self.stopped = 0

    def speak(self, text: str) -> None:
        self.spoken.append(text)

    def stop(self) -> None:
        self.stopped += 1


class FakeWakeDetector:
    def detect(self, audio_frame) -> bool:
        return False

    def reset(self) -> None:
        pass


def test_sentence_buffer_splits_sentences_and_flushes() -> None:
    buf = SentenceBuffer()
    assert buf.push("Hello ") == []
    assert buf.push("KAI! How are ") == ["Hello KAI!"]
    assert buf.push("you? Fine") == ["How are you?"]
    assert buf.flush() == "Fine"
    assert buf.flush() == ""


def test_is_stop_command() -> None:
    assert is_stop_command("Stop!")
    assert is_stop_command("  cancel  ")
    assert not is_stop_command("Play some music")


def test_voice_controller_processes_utterance_and_interrupts() -> None:
    states: list[VoiceState] = []
    transcripts: list[str] = []
    tts = FakeTTS()
    controller = VoiceController(
        VoiceConfig(),
        stt=FakeSTT("What time is it?"),
        tts=tts,
        wake_detector=FakeWakeDetector(),
        on_state=states.append,
        on_transcript=transcripts.append,
    )
    controller._enabled = True
    controller._set_state(VoiceState.IDLE)

    result = controller.process_utterance([0, 1, 2])
    assert result == "What time is it?"
    assert transcripts == ["What time is it?"]
    assert VoiceState.THINKING in states

    controller.speak_text("It is 10 AM.")
    assert tts.spoken == ["It is 10 AM."]
    assert controller.state is VoiceState.IDLE

    stop_controller = VoiceController(
        VoiceConfig(),
        stt=FakeSTT("Stop"),
        tts=tts,
        wake_detector=FakeWakeDetector(),
        on_transcript=transcripts.append,
    )
    stop_controller._enabled = True
    assert stop_controller.process_utterance([0, 1]) == ""
    assert tts.stopped >= 1


def test_voice_api_endpoints_report_status_and_interrupt(
    repository, tmp_path
) -> None:
    tts = FakeTTS()
    controller = VoiceController(
        VoiceConfig(),
        stt=FakeSTT("hi"),
        tts=tts,
        wake_detector=FakeWakeDetector(),
    )
    app = create_app(
        settings=Settings(database_path=tmp_path / "kai.db"),
        repository=repository,
        voice_controller=controller,
    )
    client = TestClient(app)

    status = client.get("/api/voice/status").json()
    assert status["enabled"] is False
    assert status["state"] == "disabled"
    assert status["wake_word"] == "hey_jarvis"

    stopped = client.post("/api/voice/stop").json()
    assert stopped["state"] == "disabled"
    assert tts.stopped == 1

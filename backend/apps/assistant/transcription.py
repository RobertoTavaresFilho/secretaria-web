"""Local audio transcription (faster-whisper). The model loads lazily, once per process."""
import logging
import os
import tempfile

from django.conf import settings

logger = logging.getLogger(__name__)

_model = None


class TranscriptionFailed(Exception):
    """code: too_long, empty, download or engine."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _load_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel

        _model = WhisperModel(settings.WHISPER_MODEL, device="cpu", compute_type="int8",
                              download_root=settings.WHISPER_DOWNLOAD_ROOT)
    return _model


class WhisperTranscriber:
    def transcribe(self, audio: bytes) -> str:
        path = ""
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as handle:
                path = handle.name
                handle.write(audio)
            segments, info = _load_model().transcribe(path, language="pt")
            if info.duration > settings.TRANSCRIPTION_MAX_SECONDS:
                raise TranscriptionFailed("too_long")
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except TranscriptionFailed:
            raise
        except Exception as exc:
            logger.error("Whisper failed (%s)", type(exc).__name__)
            raise TranscriptionFailed("engine") from None
        finally:
            if path and os.path.exists(path):
                os.remove(path)
        if not text:
            raise TranscriptionFailed("empty")
        return text


class FakeTranscriber:
    def __init__(self, text: str = "Transcrição de teste."):
        self.text = text

    def transcribe(self, audio: bytes) -> str:
        return self.text


def get_transcriber():
    return FakeTranscriber() if settings.ASSISTANT_FAKE else WhisperTranscriber()

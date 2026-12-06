import json
import os
import sys
from types import SimpleNamespace

import httpx
import pytest
from django.utils import timezone

from apps.assistant import services, texts, transcription
from apps.assistant.models import AssistantRun
from apps.assistant.transcription import (
    FakeTranscriber,
    TranscriptionFailed,
    WhisperTranscriber,
    get_transcriber,
)
from apps.whatsapp.crypto import encrypt_token
from apps.whatsapp.graph import FakeGraphClient, GraphClient, GraphError
from apps.whatsapp.models import (
    Conversation,
    Customer,
    Message,
    WhatsAppConnection,
)

TOKEN = "EAAB-super-secret-token"
SECRET_TEXT = "texto-secreto-do-audio"


def graph(handler):
    return GraphClient(TOKEN, "111", http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_download_media_two_steps_and_size_cap():
    seen = []

    def handler(request):
        seen.append((str(request.url), request.headers["authorization"]))
        if request.url.path.endswith("/1234567890"):
            return httpx.Response(200, json={"url": "https://lookaside.fbsbx.com/audio.ogg"})
        return httpx.Response(200, content=b"abc")

    assert graph(handler).download_media("1234567890") == b"abc"
    assert seen[0][0].endswith("/1234567890")
    assert seen[1][0] == "https://lookaside.fbsbx.com/audio.ogg"
    assert seen[0][1] == seen[1][1] == f"Bearer {TOKEN}"

    big = b"x" * (16 * 1024 * 1024 + 1)

    def handler_big(request):
        if request.url.path.endswith("/1234567890"):
            return httpx.Response(200, json={"url": "https://lookaside.fbsbx.com/a"})
        return httpx.Response(200, content=big)

    with pytest.raises(GraphError) as exc:
        graph(handler_big).download_media("1234567890")
    assert exc.value.kind == "message"

    def handler_http(request):
        return httpx.Response(200, json={"url": "http://cdn.example/a"})

    with pytest.raises(GraphError):
        graph(handler_http).download_media("1234567890")


def test_download_media_error_does_not_leak_token():
    def handler(request):
        if request.url.path.endswith("/1234567890"):
            return httpx.Response(200, json={"url": "https://lookaside.fbsbx.com/a"})
        raise httpx.ConnectError(f"boom {TOKEN}")

    with pytest.raises(GraphError) as exc:
        graph(handler).download_media("1234567890")
    assert TOKEN not in str(exc.value) and TOKEN not in exc.value.detail

    def handler_401(request):
        return httpx.Response(401, json={"error": {"message": f"bad {TOKEN}", "code": 190}})

    with pytest.raises(GraphError) as exc:
        graph(handler_401).download_media("1234567890")
    assert TOKEN not in str(exc.value)


def test_fake_graph_download_media():
    assert FakeGraphClient("t", "1").download_media("m") == b"fake-audio"


@pytest.fixture
def ctx(people, settings, monkeypatch):
    settings.ASSISTANT_FAKE = True
    settings.WHATSAPP_FAKE_GRAPH = True
    restaurant = people["admin"].restaurant
    WhatsAppConnection.objects.create(
        restaurant=restaurant, phone_number_id="PN1", waba_id="W", display_phone="5511",
        token_encrypted=encrypt_token("tok"), assistant_enabled=True, assistant_name="Bia",
        status=WhatsAppConnection.Status.ACTIVE)
    customer = Customer.objects.create(restaurant=restaurant, wa_id="5511999990001",
                                       profile_name="Ana")
    conversation = Conversation.objects.create(restaurant=restaurant, customer=customer,
                                               last_inbound_at=timezone.now())
    message = Message.objects.create(
        restaurant=restaurant, conversation=conversation, direction=Message.Direction.INBOUND,
        kind=Message.Kind.AUDIO, media_id="1234567890", status=Message.Status.RECEIVED)
    scheduled = []
    monkeypatch.setattr(services, "schedule_answer", lambda c, m: scheduled.append((c, m)))
    return SimpleNamespace(restaurant=restaurant, conversation=conversation, message=message,
                           scheduled=scheduled)


class Failing:
    def __init__(self, code):
        self.code = code

    def transcribe(self, audio):
        raise TranscriptionFailed(self.code)


def system_messages(ctx):
    return list(Message.objects.filter(conversation=ctx.conversation,
                                       direction=Message.Direction.OUTBOUND)
                .values_list("text", flat=True))


def test_transcribe_stores_text_and_schedules_answer(ctx):
    assert services.transcribe(ctx.message.pk, transcriber=FakeTranscriber(SECRET_TEXT)) is True
    ctx.message.refresh_from_db()
    assert ctx.message.transcript == SECRET_TEXT
    assert ctx.scheduled == [(ctx.conversation.pk, ctx.message.pk)]


@pytest.mark.parametrize("code", ["engine", "empty", "too_long"])
def test_transcription_failure_hands_off_with_audio_notice(ctx, code):
    services.transcribe(ctx.message.pk, transcriber=Failing(code))
    ctx.conversation.refresh_from_db()
    assert ctx.conversation.status == Conversation.Status.WAITING_HUMAN
    assert ctx.conversation.handoff_reason == "Áudio sem transcrição"
    assert any(texts.NOTICES["Áudio sem transcrição"] in t for t in system_messages(ctx))
    assert ctx.scheduled == []


def test_too_long_audio_hands_off(ctx, monkeypatch):
    class Model:
        def __init__(self, *a, **k):
            pass

        def transcribe(self, path, **k):
            def boom():
                raise AssertionError("segments consumed")
                yield
            return boom(), SimpleNamespace(duration=999)

    monkeypatch.setattr(transcription, "_load_model", lambda: Model())
    services.transcribe(ctx.message.pk, transcriber=WhisperTranscriber())
    ctx.conversation.refresh_from_db()
    assert ctx.conversation.handoff_reason == "Áudio sem transcrição"


def test_download_failure_hands_off(ctx, monkeypatch):
    def fail(self, media_id):
        raise GraphError("temporary", None, "x")

    monkeypatch.setattr(FakeGraphClient, "download_media", fail)
    services.transcribe(ctx.message.pk, transcriber=FakeTranscriber())
    ctx.conversation.refresh_from_db()
    assert ctx.conversation.handoff_reason == "Áudio sem transcrição"


@pytest.mark.parametrize("status", [Conversation.Status.HUMAN,
                                    Conversation.Status.WAITING_HUMAN])
def test_transcribe_in_human_conversation_only_stores_text(ctx, status):
    Conversation.objects.filter(pk=ctx.conversation.pk).update(status=status)
    services.transcribe(ctx.message.pk, transcriber=FakeTranscriber(SECRET_TEXT))
    ctx.message.refresh_from_db()
    assert ctx.message.transcript == SECRET_TEXT
    assert ctx.scheduled == []
    services.transcribe(ctx.message.pk, transcriber=Failing("engine"))
    ctx.conversation.refresh_from_db()
    assert ctx.conversation.status == status
    assert system_messages(ctx) == []


def test_transcribe_without_active_assistant_only_stores_text(ctx):
    WhatsAppConnection.objects.update(assistant_enabled=False)
    services.transcribe(ctx.message.pk, transcriber=FakeTranscriber(SECRET_TEXT))
    ctx.message.refresh_from_db()
    assert ctx.message.transcript == SECRET_TEXT
    assert ctx.scheduled == []
    assert AssistantRun.objects.count() == 0


def test_temp_file_removed(monkeypatch):
    paths = []

    class Model:
        def transcribe(self, path, **kwargs):
            paths.append(path)
            assert os.path.exists(path) and kwargs["language"] == "pt"
            return iter([SimpleNamespace(text=" Olá "), SimpleNamespace(text="mundo ")]), \
                SimpleNamespace(duration=5)

    monkeypatch.setattr(transcription, "_load_model", lambda: Model())
    assert WhisperTranscriber().transcribe(b"audio") == "Olá mundo"
    assert not os.path.exists(paths[0])

    class Broken(Model):
        def transcribe(self, path, **kwargs):
            paths.append(path)
            raise RuntimeError("x")

    monkeypatch.setattr(transcription, "_load_model", lambda: Broken())
    with pytest.raises(TranscriptionFailed) as exc:
        WhisperTranscriber().transcribe(b"audio")
    assert exc.value.code == "engine"
    assert not os.path.exists(paths[1])


def test_empty_transcript_fails(monkeypatch):
    class Model:
        def transcribe(self, path, **kwargs):
            return iter([SimpleNamespace(text="  ")]), SimpleNamespace(duration=1)

    monkeypatch.setattr(transcription, "_load_model", lambda: Model())
    with pytest.raises(TranscriptionFailed) as exc:
        WhisperTranscriber().transcribe(b"audio")
    assert exc.value.code == "empty"


def test_model_loaded_lazily_once(monkeypatch):
    calls = []

    class FakeWhisperModel:
        def __init__(self, name, **kwargs):
            calls.append((name, kwargs))

    monkeypatch.setitem(sys.modules, "faster_whisper",
                        SimpleNamespace(WhisperModel=FakeWhisperModel))
    monkeypatch.setattr(transcription, "_model", None)
    assert calls == []
    first = transcription._load_model()
    assert transcription._load_model() is first
    assert len(calls) == 1
    assert calls[0][1]["device"] == "cpu" and calls[0][1]["compute_type"] == "int8"


def test_get_transcriber_fake_in_fake_mode(settings):
    settings.ASSISTANT_FAKE = True
    assert isinstance(get_transcriber(), FakeTranscriber)
    settings.ASSISTANT_FAKE = False
    assert isinstance(get_transcriber(), WhisperTranscriber)


def test_transcription_task_routed_to_own_queue():
    from config.celery import app

    route = app.amqp.router.route({}, "apps.assistant.tasks.transcribe_message")
    assert route["queue"].name == "transcription"
    from apps.assistant.tasks import transcribe_message
    assert transcribe_message.time_limit == 150 and transcribe_message.soft_time_limit == 120


def test_task_runs_service(ctx, settings):
    from apps.assistant.tasks import transcribe_message
    transcribe_message.apply(args=[ctx.message.pk])
    ctx.message.refresh_from_db()
    assert ctx.message.transcript == "Transcrição de teste."


def test_schedule_transcription_never_raises(monkeypatch):
    from apps.assistant import tasks

    def boom(*a, **k):
        raise RuntimeError("broker down")

    monkeypatch.setattr(tasks.transcribe_message, "apply_async", boom)
    services.schedule_transcription(1)


def test_logs_have_no_content(ctx, caplog):
    caplog.set_level("DEBUG")
    services.transcribe(ctx.message.pk, transcriber=FakeTranscriber(SECRET_TEXT))
    services.transcribe(ctx.message.pk, transcriber=Failing("engine"))
    assert SECRET_TEXT not in caplog.text
    json.dumps(caplog.text)


def test_download_media_rejects_non_numeric_id_without_request():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={})

    for bad in ("../me", "12 34", "abc", "", "12/34", "１２３"):
        with pytest.raises(GraphError) as exc:
            graph(handler).download_media(bad)
        assert exc.value.kind == "message"
    assert calls == []


@pytest.mark.parametrize("url", [
    "https://evil.example/a", "https://fbsbx.com.evil.example/a",
    "https://notfacebook.com/a", "http://lookaside.fbsbx.com/a",
    "https://lookaside.fbsbx.com@evil.example/a"])
def test_download_media_never_sends_token_to_untrusted_host(url):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, json={"url": url})

    with pytest.raises(GraphError) as exc:
        graph(handler).download_media("1234567890")
    assert url not in str(exc.value) and exc.value.kind == "message"
    assert len(seen) == 1  # only the Graph lookup; the URL was never fetched


@pytest.mark.parametrize("host", ["lookaside.fbsbx.com", "cdn.whatsapp.net",
                                  "scontent.facebook.com"])
def test_download_media_accepts_meta_hosts(host):
    def handler(request):
        if request.url.host == "graph.facebook.com":
            return httpx.Response(200, json={"url": f"https://{host}/a"})
        return httpx.Response(200, content=b"ok")

    assert graph(handler).download_media("1234567890") == b"ok"


def test_transcribe_skips_when_transcript_exists(ctx, monkeypatch):
    Message.objects.filter(pk=ctx.message.pk).update(transcript="ja existe")

    def boom(self, media_id):
        raise AssertionError("downloaded again")

    monkeypatch.setattr(FakeGraphClient, "download_media", boom)
    assert services.transcribe(ctx.message.pk, transcriber=Failing("engine")) is True
    ctx.message.refresh_from_db()
    ctx.conversation.refresh_from_db()
    assert ctx.message.transcript == "ja existe"
    assert ctx.conversation.status == Conversation.Status.AUTOMATION
    assert ctx.scheduled == []

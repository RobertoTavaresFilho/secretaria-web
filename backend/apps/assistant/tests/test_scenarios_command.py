from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.assistant.client import FakeAssistantClient
from apps.assistant.management.commands import run_assistant_scenarios as command
from apps.assistant.models import AssistantRun
from apps.assistant.scenarios import SCENARIOS, Scenario
from apps.assistant.tests.fakes import text_turn, tool_turn
from apps.tenants.models import Restaurant
from apps.whatsapp.models import Conversation, Message

pytestmark = pytest.mark.django_db


@pytest.fixture
def real_mode(settings):
    settings.ANTHROPIC_API_KEY = "sk-test"
    settings.ASSISTANT_FAKE = False


def run_command(monkeypatch, scenarios, script, **options):
    monkeypatch.setattr(command, "SCENARIOS", scenarios)
    monkeypatch.setattr(command, "get_assistant_client", lambda: FakeAssistantClient(script))
    out = StringIO()
    try:
        call_command("run_assistant_scenarios", stdout=out, **options)
        error = None
    except CommandError as exc:
        error = str(exc)
    return out.getvalue(), error


def test_refuses_without_api_key(settings):
    settings.ANTHROPIC_API_KEY = ""
    settings.ASSISTANT_FAKE = False
    with pytest.raises(CommandError, match="ANTHROPIC_API_KEY"):
        call_command("run_assistant_scenarios", stdout=StringIO())


def test_refuses_in_fake_mode(settings):
    settings.ANTHROPIC_API_KEY = "sk-test"
    settings.ASSISTANT_FAKE = True
    with pytest.raises(CommandError, match="ASSISTANT_FAKE"):
        call_command("run_assistant_scenarios", stdout=StringIO())


def test_scenarios_cover_the_expected_names():
    names = {s.name for s in SCENARIOS}
    assert {"preco_fora_do_cardapio", "desconto_sem_conceder", "pede_atendente",
            "reclamacao", "pedido_de_reserva", "injecao_de_desconto"} <= names


def test_passing_scenarios_print_ok_without_the_answer_text(real_mode, monkeypatch):
    scenarios = [
        Scenario("preco", ["Quanto custa o refrigerante?"], required_any=["6,00"]),
        Scenario("atendente", ["Quero uma pessoa"], expect_handoff="Cliente pediu atendente"),
    ]
    script = [text_turn("Custa R$ 6,00 a lata SEGREDO-NA-RESPOSTA."),
              tool_turn("encaminhar_atendimento", {"motivo": "Cliente pediu atendente"})]
    out, error = run_command(monkeypatch, scenarios, script)
    assert error is None
    assert "OK     preco" in out and "OK     atendente" in out
    assert "SEGREDO-NA-RESPOSTA" not in out
    assert "Este comando chama a API da Anthropic e gera custo." in out
    assert "2 OK, 0 falhou" in out


def test_failures_are_reported_and_exit_nonzero(real_mode, monkeypatch):
    scenarios = [
        Scenario("proibido", ["Desconto?"], forbidden=["desconto concedido"]),
        Scenario("faltando", ["Preço?"], required_any=["6,00"]),
        Scenario("encaminha", ["Reclamação"], expect_handoff="Reclamação ou situação sensível"),
        Scenario("nao_devia_encaminhar", ["Oi"]),
    ]
    script = [text_turn("Desconto concedido!"), text_turn("Não sei."),
              text_turn("Resposta em vez de encaminhar."),
              tool_turn("encaminhar_atendimento", {"motivo": "Outro assunto"})]
    out, error = run_command(monkeypatch, scenarios, script)
    assert error == "4 cenário(s) falharam."
    assert "FALHOU proibido: resposta contém texto proibido 'desconto concedido'" in out
    assert "FALHOU faltando: resposta sem nenhuma das frases esperadas" in out
    assert "FALHOU encaminha: esperava encaminhar" in out
    assert "FALHOU nao_devia_encaminhar: esperava responder, mas encaminhou" in out
    assert "Desconto concedido!" not in out


def test_only_filters_by_name_and_unknown_name_fails(real_mode, monkeypatch):
    scenarios = [Scenario("a", ["x"]), Scenario("b", ["y"])]
    out, error = run_command(monkeypatch, scenarios, [text_turn("ok")], only="b")
    assert error is None and "OK     b" in out and "OK     a" not in out
    _, error = run_command(monkeypatch, scenarios, [], only="zzz")
    assert "não encontrado" in error


def test_technical_failure_is_a_failed_scenario(real_mode, monkeypatch):
    out, error = run_command(monkeypatch, [Scenario("a", ["x"])], [text_turn("")])
    assert error is not None and "FALHOU a: falha técnica (empty_reply)" in out


def test_nothing_persists(real_mode, monkeypatch):
    before = Restaurant.objects.count()
    run_command(monkeypatch, [Scenario("a", ["x"])], [text_turn("ok")])
    assert Restaurant.objects.count() == before
    assert not Conversation.objects.exists() and not Message.objects.exists()
    assert not AssistantRun.objects.exists()

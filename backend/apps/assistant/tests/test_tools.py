from datetime import date

import pytest

from apps.assistant import texts, tools
from apps.assistant.tests.test_prompt import publish

TODAY = date(2026, 12, 5)
HOURS = {"weekly": [{"weekday": d, "opens_at": "12:00", "closes_at": "15:00"}
                    for d in range(7)],
         "exceptions": [{"date": "2026-12-24", "closed": False, "periods": [
             {"opens_at": "18:00", "closes_at": "22:00"}]}]}


@pytest.fixture
def restaurant(people, client_for):
    publish(client_for(people["admin"]), "hours", HOURS)
    return people["admin"].restaurant


def run(restaurant, name, data):
    return tools.execute_tool(restaurant, name, data, TODAY)


def test_consultar_horarios_returns_effective_periods(restaurant):
    weekly = run(restaurant, "consultar_horarios", {"data": "2026-12-07"})
    assert not weekly.is_error and weekly.handoff_reason is None
    assert weekly.result["periodos"] == [{"abre": "12:00", "fecha": "15:00"}]
    assert weekly.result["aberto"] is True and weekly.result["origem"] == "semana"

    exception = run(restaurant, "consultar_horarios", {"data": "2026-12-24"})
    assert exception.result["periodos"] == [{"abre": "18:00", "fecha": "22:00"}]
    assert exception.result["origem"] == "excecao"

    holiday = run(restaurant, "consultar_horarios", {"data": "2026-12-25"})
    assert holiday.result["feriado"] == "Natal"
    assert holiday.result["tipo_feriado"] == "feriado"
    assert weekly.result["tipo_feriado"] is None


@pytest.mark.parametrize("day,error", [("2026-12-05", False), ("2027-02-03", False),
                                       ("2027-02-04", True)])
def test_consultar_horarios_boundaries(restaurant, day, error):
    assert run(restaurant, "consultar_horarios", {"data": day}).is_error is error


@pytest.mark.parametrize("value", ["amanhã", "2026-1-5", "2026-12-5", "2026-13-40", "", None, 5,
                                   "2026-12-04", "2027-03-01"])
def test_consultar_horarios_rejects_bad_or_far_dates(restaurant, value):
    outcome = run(restaurant, "consultar_horarios", {"data": value})
    assert outcome.is_error and isinstance(outcome.result["erro"], str)
    assert outcome.result["erro"]


def test_consultar_horarios_without_published_hours(people):
    outcome = run(people["admin"].restaurant, "consultar_horarios", {"data": "2026-12-07"})
    assert outcome.is_error


def test_encaminhar_atendimento_valid_reason_sets_handoff(restaurant):
    for reason in texts.MODEL_REASONS:
        outcome = run(restaurant, "encaminhar_atendimento", {"motivo": reason})
        assert not outcome.is_error and outcome.handoff_reason == reason


@pytest.mark.parametrize("reason", [*texts.SYSTEM_REASONS, "qualquer", None])
def test_encaminhar_atendimento_rejects_system_or_unknown_reason(restaurant, reason):
    outcome = run(restaurant, "encaminhar_atendimento", {"motivo": reason})
    assert outcome.is_error and outcome.handoff_reason is None


def test_unknown_tool_is_error(restaurant):
    assert run(restaurant, "apagar_tudo", {}).is_error


def test_tools_are_strict():
    assert {t["name"] for t in tools.TOOLS} == {"consultar_horarios", "encaminhar_atendimento"}
    for tool in tools.TOOLS:
        assert tool["strict"] is True
        assert tool["input_schema"]["additionalProperties"] is False
    enum = tools.TOOLS[1]["input_schema"]["properties"]["motivo"]["enum"]
    assert tuple(enum) == texts.MODEL_REASONS

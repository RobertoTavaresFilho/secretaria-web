"""Domain tools exposed to the model. The tenant always comes from the caller."""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from apps.assistant import texts
from apps.configuration.services import read

MAX_DAYS_AHEAD = 60
WEEKDAYS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira",
            "sábado", "domingo")

TOOLS = [
    {
        "name": "consultar_horarios",
        "description": ("Consulta o horário de funcionamento do restaurante em uma data "
                        "específica, considerando exceções e feriados. Use para hoje, amanhã "
                        "ou qualquer dia pedido."),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"data": {"type": "string",
                                    "description": "Data no formato AAAA-MM-DD."}},
            "required": ["data"],
            "additionalProperties": False,
        },
    },
    {
        "name": "encaminhar_atendimento",
        "description": ("Encaminha a conversa para um funcionário do restaurante. Use quando "
                        "não houver resposta nos dados, para reservas, reclamações ou quando o "
                        "cliente pedir uma pessoa. Não escreva aviso ao cliente."),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"motivo": {"type": "string", "enum": list(texts.MODEL_REASONS),
                                      "description": "Motivo do encaminhamento."}},
            "required": ["motivo"],
            "additionalProperties": False,
        },
    },
]


@dataclass
class ToolOutcome:
    result: dict = field(default_factory=dict)
    is_error: bool = False
    handoff_reason: str | None = None


def _error(message: str) -> ToolOutcome:
    return ToolOutcome({"erro": message}, is_error=True)


def _hours(restaurant, tool_input, today: date) -> ToolOutcome:
    raw = tool_input.get("data") if isinstance(tool_input, dict) else None
    try:
        if not isinstance(raw, str) or len(raw) != 10:
            raise ValueError
        day = datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return _error("Data inválida. Use o formato AAAA-MM-DD.")
    if day < today:
        return _error("A data já passou. Informe hoje ou uma data futura.")
    if day > today + timedelta(days=MAX_DAYS_AHEAD):
        return _error(f"Só consulto datas até {MAX_DAYS_AHEAD} dias à frente.")
    effective = read.effective_hours(restaurant, day)
    if effective is None:
        return _error("Os horários ainda não foram publicados. Encaminhe com "
                      '"Sem resposta na base".')
    periods = [{"abre": f"{o:%H:%M}", "fecha": f"{c:%H:%M}"} for o, c in effective.periods]
    result = {"data": day.isoformat(), "dia_da_semana": WEEKDAYS[day.weekday()],
              "aberto": bool(periods), "periodos": periods,
              "origem": "excecao" if effective.source == "exception" else "semana",
              "feriado": effective.holiday,
              "tipo_feriado": effective.holiday_kind}
    return ToolOutcome(result)


def execute_tool(restaurant, name: str, tool_input: dict, today: date) -> ToolOutcome:
    if name == "consultar_horarios":
        return _hours(restaurant, tool_input, today)
    if name == "encaminhar_atendimento":
        reason = tool_input.get("motivo") if isinstance(tool_input, dict) else None
        if reason not in texts.MODEL_REASONS:
            return _error("Motivo inválido.")
        return ToolOutcome({"ok": True}, handoff_reason=reason)
    return _error("Ferramenta desconhecida.")

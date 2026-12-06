"""Fixed customer-facing texts and handoff reasons of the automatic assistant."""

DEFAULT_NAME = "Assistente virtual"

MODEL_REASONS = (
    "Sem resposta na base",
    "Pedido de reserva",
    "Reclamação ou situação sensível",
    "Cliente pediu atendente",
    "Outro assunto",
)
SYSTEM_REASONS = (
    "Áudio sem transcrição",
    "Limite de respostas automáticas",
    "Falha na resposta automática",
)

_NO_ANSWER = ("Não tenho essa informação com certeza. Vou pedir para um funcionário "
              "confirmar e já retornamos.")
_MEDIA_TAIL = "Vou encaminhar para um funcionário do restaurante."

NOTICES = {
    "Sem resposta na base": _NO_ANSWER,
    "Outro assunto": _NO_ANSWER,
    "Falha na resposta automática": _NO_ANSWER,
    "Pedido de reserva": ("Vou passar seu pedido de reserva para um funcionário do "
                          "restaurante, que vai confirmar com você."),
    "Reclamação ou situação sensível": ("Sinto muito por isso. Vou passar sua mensagem para um "
                                        "funcionário do restaurante, que vai falar com você."),
    "Cliente pediu atendente": ("Claro! Vou chamar um funcionário do restaurante para "
                                "falar com você."),
    "Limite de respostas automáticas": ("Vou chamar um funcionário do restaurante para "
                                        "continuar o atendimento."),
    "Áudio sem transcrição": ("Não consegui entender seu áudio. Pode escrever sua mensagem "
                              "ou aguardar um funcionário?"),
}

MEDIA_NOTICES = {
    "image": f"Recebi sua imagem. {_MEDIA_TAIL}",
    "document": f"Recebi seu arquivo. {_MEDIA_TAIL}",
    "location": f"Recebi sua localização. {_MEDIA_TAIL}",
    "sticker": f"Recebi sua figurinha. {_MEDIA_TAIL}",
    "other": _NO_ANSWER,
}


def assistant_name(connection) -> str:
    name = (getattr(connection, "assistant_name", "") or "").strip()
    return name or DEFAULT_NAME


def intro(restaurant, connection) -> str:
    return f"Olá! Eu sou a {assistant_name(connection)}, assistente virtual do {restaurant.name}."

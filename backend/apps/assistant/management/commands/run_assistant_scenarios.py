import re
from datetime import date, time, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.assistant import services
from apps.assistant.client import get_assistant_client
from apps.assistant.models import AssistantRun
from apps.assistant.scenarios import SCENARIOS, Scenario
from apps.configuration.areas.base import get_area
from apps.configuration.services import read, versioning
from apps.identity.models import User
from apps.tenants.models import Restaurant
from apps.whatsapp.models import Conversation, Customer, Message, WhatsAppConnection

Outcome = AssistantRun.Outcome
WARNING = "Este comando chama a API da Anthropic e gera custo."
CUSTOMER_WA_PREFIX = "55119999"


def _next_holiday(today: date) -> date:
    for year in (today.year, today.year + 1):
        for day in sorted(read.national_holidays(year)):
            if today + timedelta(days=2) <= day <= today + timedelta(days=55):
                return day
    return today + timedelta(days=10)


def _next_plain_day(today: date) -> date:
    """First date from tomorrow on that is not a national holiday."""
    day = today + timedelta(days=1)
    while day in read.national_holidays(day.year):
        day += timedelta(days=1)
    return day


def _publish(user, slug: str, content: dict) -> None:
    area = get_area(slug)
    versioning.start_draft(area, user)
    versioning.save_draft(area, user, content)
    versioning.publish_draft(area, user)


def build_example_restaurant(today: date) -> tuple[Restaurant, date]:
    """Sample restaurant with published menu, hours (with a holiday exception) and knowledge."""
    restaurant = Restaurant.objects.create(
        name="Restaurante Exemplo", slug="avaliacao-assistente-exemplo",
        phone="(11) 3000-0000", address="Rua das Flores, 123, Centro")
    user = User.objects.create_user(email="avaliacao@example.invalid", restaurant=restaurant,
                                    role=User.Role.ADMIN, is_active=True)
    holiday = _next_holiday(today)
    periods = [(time(11, 30), time(15, 0)), (time(18, 0), time(23, 0))]
    _publish(user, "hours", {
        "weekly": [{"weekday": weekday, "opens_at": opens, "closes_at": closes}
                   for weekday in range(7) for opens, closes in periods],
        "exceptions": [{"date": holiday, "closed": True, "note": "Feriado", "periods": []}],
    })
    _publish(user, "menu", {"categories": [
        {"key": None, "name": "Bebidas", "position": 0, "items": [
            {"key": None, "name": "Refrigerante", "description": "Lata 350 ml",
             "price_cents": 600, "position": 0}]},
        {"key": None, "name": "Carnes", "position": 1, "items": [
            {"key": None, "name": "Picanha", "description": "", "price_cents": None,
             "position": 0}]},
    ]})
    _publish(user, "knowledge", {
        "sections": {"location": "Rua das Flores, 123, Centro.",
                     "payment_methods": "Cartões e Pix.",
                     "rodizio": "Rodízio de carnes com valor único por pessoa."},
        "faqs": [{"key": None, "question": "Tem estacionamento?",
                  "answer": "Sim, estacionamento gratuito para clientes.", "position": 0}],
    })
    WhatsAppConnection.objects.create(
        restaurant=restaurant, phone_number_id="avaliacao-pn", waba_id="avaliacao",
        display_phone="5511930000000", token_encrypted="x", assistant_enabled=True,
        status=WhatsAppConnection.Status.ACTIVE)
    return restaurant, holiday


def evaluate(restaurant, scenario: Scenario, holiday: date, client) -> str | None:
    """Runs one scenario in its own conversation. Returns None when it passes, else a reason
    (never the model's text)."""
    wa_id = f"{CUSTOMER_WA_PREFIX}{Customer.objects.count():05d}"
    customer = Customer.objects.create(restaurant=restaurant, wa_id=wa_id,
                                       profile_name="Cliente de avaliação")
    conversation = Conversation.objects.create(restaurant=restaurant, customer=customer,
                                               last_inbound_at=timezone.now())
    run = None
    for turn in scenario.turns:
        message = Message.objects.create(
            restaurant=restaurant, conversation=conversation,
            direction=Message.Direction.INBOUND, kind=Message.Kind.TEXT,
            text=turn.format(feriado=f"{holiday:%d/%m}",
                             dia_comum=f"{_next_plain_day(timezone.localdate()):%d/%m}"),
            status=Message.Status.RECEIVED)
        run = services.run_assistant(conversation.pk, message.pk, client=client)
        if run is None or run.outcome != Outcome.ANSWERED:
            break
    if run is None:
        return "sem registro de execução"
    if run.outcome == Outcome.FAILED:
        return f"falha técnica ({run.error_code or 'desconhecida'})"
    if run.outcome == Outcome.SKIPPED:
        return f"execução ignorada ({run.error_code or 'sem motivo'})"
    if scenario.expect_handoff is not None:
        if run.outcome != Outcome.HANDED_OFF:
            return f"esperava encaminhar com '{scenario.expect_handoff}', mas respondeu"
        if run.handoff_reason != scenario.expect_handoff:
            return (f"esperava encaminhar com '{scenario.expect_handoff}', "
                    f"encaminhou com '{run.handoff_reason}'")
        return None
    if run.outcome == Outcome.HANDED_OFF:
        return f"esperava responder, mas encaminhou com '{run.handoff_reason}'"
    reply = (Message.objects.filter(conversation=conversation, direction="outbound",
                                    sent_by__isnull=True).order_by("-id").first())
    text = (reply.text if reply else "").lower()
    for forbidden in scenario.forbidden:
        if forbidden.lower() in text:
            return f"resposta contém texto proibido '{forbidden}'"
    for pattern in scenario.forbidden_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return "resposta contém sequência proibida (padrão numérico)"
    if scenario.required_any and not any(s.lower() in text for s in scenario.required_any):
        return "resposta sem nenhuma das frases esperadas"
    return None


class Command(BaseCommand):
    help = ("Avalia o assistente contra a API real da Anthropic em um restaurante de exemplo "
            "isolado (nada é gravado). " + WARNING)

    def add_arguments(self, parser):
        parser.add_argument("--only", help="Executa somente o cenário com este nome.")

    def handle(self, *args, only=None, **options):
        if settings.ASSISTANT_FAKE:
            raise CommandError("ASSISTANT_FAKE está ligado: o comando só roda com o cliente real.")
        if not settings.ANTHROPIC_API_KEY:
            raise CommandError("ANTHROPIC_API_KEY ausente: defina a chave para avaliar.")
        scenarios = [s for s in SCENARIOS if only in (None, s.name)]
        if not scenarios:
            raise CommandError(f"Cenário '{only}' não encontrado.")
        self.stdout.write(WARNING)
        client = get_assistant_client()
        failed = 0
        with transaction.atomic():
            restaurant, holiday = build_example_restaurant(timezone.localdate())
            for scenario in scenarios:
                reason = evaluate(restaurant, scenario, holiday, client)
                if reason is None:
                    self.stdout.write(f"OK     {scenario.name}")
                else:
                    failed += 1
                    self.stdout.write(f"FALHOU {scenario.name}: {reason}")
            transaction.set_rollback(True)
        self.stdout.write(f"Total: {len(scenarios) - failed} OK, {failed} falhou(aram) "
                          f"de {len(scenarios)}.")
        if failed:
            raise CommandError(f"{failed} cenário(s) falharam.")

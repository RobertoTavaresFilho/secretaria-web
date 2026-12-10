"""Reservations REST API for the staff panel. Tenant always comes from request.user."""
import calendar
import datetime as dt
import re
from zoneinfo import ZoneInfo

from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework import status as http
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.identity.models import User
from apps.reservations import alerts, availability
from apps.reservations import services as svc
from apps.reservations.availability import FORCEABLE
from apps.reservations.models import Reservation
from apps.tenants.permissions import RestaurantMember
from apps.whatsapp.api.panel import MAX_PAGE
from apps.whatsapp.services import mask_phone

PAGE_SIZE = 30
S = Reservation.Status
VALID_STATUSES = {value for value, _ in S.choices}
NOT_FOUND = "Reserva não encontrada."
PARTY_INVALID = "Informe a quantidade de pessoas."


# helpers ------------------------------------------------------------------------------

def _bad(detail):
    return Response({"detail": detail}, status=http.HTTP_400_BAD_REQUEST)


def _not_found():
    return Response({"detail": NOT_FOUND}, status=http.HTTP_404_NOT_FOUND)


def _page(request) -> int:
    try:
        return min(max(int(request.query_params.get("page", "1")), 1), MAX_PAGE)
    except ValueError:
        return 1


def _privileged(user) -> bool:
    return user.role in (User.Role.ADMIN, User.Role.MANAGER)


def _local_now(restaurant) -> dt.datetime:
    return timezone.now().astimezone(ZoneInfo(restaurant.timezone)).replace(tzinfo=None)


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^\d{2}:\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-\d{2}$")


def _parse_date(value):
    if not isinstance(value, str) or not DATE_RE.match(value):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def _actor_name(user):
    return None if user is None else (user.full_name or user.email)


def _scoped(request):
    return Reservation.objects.filter(restaurant=request.user.restaurant)


# serialization ------------------------------------------------------------------------

def _item(r, local_now, out_of_rules=None):
    item = {
        "id": r.pk,
        "date": r.date.isoformat(),
        "time": r.time.strftime("%H:%M"),
        "customer_name": r.customer_name,
        "contact_phone_masked": mask_phone(r.contact_phone),
        "party_size": r.party_size,
        "status": r.status,
        "status_label": S(r.status).label,
        "source": r.source,
        "forced": r.forced,
        "forced_reasons": r.forced_reasons,
        "large_group_alert": r.large_group_alert,
        "large_group_seen": r.large_group_seen_at is not None,
        "pending_overdue": r.pending_alerted_at is not None,
        "past_pending": r.status == S.PENDING
        and dt.datetime.combine(r.date, r.time) <= local_now,
    }
    if out_of_rules is not None:
        item["out_of_rules"] = out_of_rules
    return item


def _can(r, user, local_now):
    privileged = _privileged(user)
    today = local_now.date()
    completable = ((r.status in svc.COMPLETABLE and today >= r.date)
                   or (r.status == S.EXPIRED and today == r.date))
    return {
        "edit": r.status in svc.EDITABLE,
        "approve": r.status == S.PENDING and privileged,
        "decline": r.status == S.PENDING and privileged,
        "cancel": r.status in svc.CANCELLABLE,
        "complete": completable,
        "force": privileged,
        "seen": r.large_group_alert and r.large_group_seen_at is None and privileged,
    }


def _detail(request, pk):
    r = (_scoped(request).select_related("created_by")
         .prefetch_related("events__actor").get(pk=pk))
    local_now = _local_now(request.user.restaurant)
    events = sorted(r.events.all(), key=lambda e: (e.created_at, e.pk))
    return {
        **_item(r, local_now),
        "contact_phone": r.contact_phone,
        "notes": r.notes,
        "events": [{"kind": e.kind, "actor_name": _actor_name(e.actor),
                    "from_status": e.from_status, "to_status": e.to_status,
                    "changes": e.changes, "created_at": e.created_at} for e in events],
        "can": _can(r, request.user, local_now),
    }


def _out_of_rules(shifts, interval, r) -> bool:
    if r.status not in svc.EDITABLE:
        return False
    shift = availability.shift_for(shifts, r.time)
    if shift is None:
        broken = {"closed"}
    else:
        broken = set()
        if r.time > shift.window_end:
            broken.add("outside_window")
        offset = (r.time.hour * 60 + r.time.minute) - (shift.opens_at.hour * 60
                                                       + shift.opens_at.minute)
        if offset % interval:
            broken.add("off_grid")
    return bool(broken - (set(r.forced_reasons) if r.forced else set()))


def _counts(request):
    return alerts.counts(request.user.restaurant, request.user)


# errors -------------------------------------------------------------------------------

def _run(request, call):
    """Run a service call and map its exceptions. Returns (result, error_response)."""
    user = request.user
    try:
        return call(), None
    except Reservation.DoesNotExist:
        return None, _not_found()
    except svc.ReservationRejected as exc:
        forceable = (bool(exc.violations) and _privileged(user)
                     and all(v.code in FORCEABLE for v in exc.violations))
        return None, Response({
            "detail": exc.detail,
            "violations": [{"code": v.code, "message": v.message} for v in exc.violations],
            "forceable": forceable,
        }, status=http.HTTP_409_CONFLICT)
    except svc.ReservationConflict as exc:
        return None, Response({"detail": exc.detail}, status=http.HTTP_409_CONFLICT)
    except PermissionError as exc:
        record_event(actor=user, tenant=user.restaurant, action="authorization.denied",
                     result=AuditEvent.Result.DENIED,
                     metadata={"permission": "reservations", "method": request.method})
        return None, Response({"detail": str(exc)}, status=http.HTTP_403_FORBIDDEN)
    except svc.ReservationInvalid as exc:
        return None, _bad(str(exc))


def _flag(body, key):
    return body.get(key) is True


def _body(request):
    return request.data if hasattr(request.data, "get") else {}


def _party_size(value):
    if isinstance(value, bool):
        raise svc.ReservationInvalid(PARTY_INVALID)
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value)
    raise svc.ReservationInvalid(PARTY_INVALID)


def _input(body):
    day = _parse_date(body.get("date"))
    if day is None:
        raise svc.ReservationInvalid("Informe uma data válida (AAAA-MM-DD).")
    raw_time = body.get("time")
    try:
        if not isinstance(raw_time, str) or not TIME_RE.match(raw_time):
            raise ValueError
        at = dt.time.fromisoformat(raw_time)
    except ValueError:
        raise svc.ReservationInvalid("Informe um horário válido (HH:MM).") from None
    party = _party_size(body.get("party_size"))
    for key in ("customer_name", "contact_phone", "notes"):
        if body.get(key) is not None and not isinstance(body.get(key), str):
            raise svc.ReservationInvalid("Dados inválidos.")
    return svc.ReservationInput(
        customer_name=body.get("customer_name") or "",
        contact_phone=body.get("contact_phone") or "", date=day, time=at,
        party_size=party, notes=body.get("notes") or "")


# views --------------------------------------------------------------------------------

def _day_view(request, day):
    restaurant = request.user.restaurant
    shifts = availability.shifts(restaurant, day)
    rules = availability.rules_for(restaurant)
    interval = availability.interval_minutes(rules) if rules else availability.DEFAULT_INTERVAL
    capacity = rules.get("total_capacity") if rules else None
    shift_rows = []
    for shift in shifts:
        people = availability.shift_people(restaurant, day, shift)
        shift_rows.append({
            "opens_at": shift.opens_at.strftime("%H:%M"),
            "closes_at": shift.closes_at.strftime("%H:%M"),
            "window_end": shift.window_end.strftime("%H:%M"),
            "people": people, "capacity": capacity,
            "over_capacity": capacity is not None and people > capacity})
    local_now = _local_now(restaurant)
    rows = _scoped(request).filter(date=day).order_by("time", "id")
    return Response({
        "date": day.isoformat(), "timezone": restaurant.timezone, "shifts": shift_rows,
        "reservations": [_item(r, local_now, _out_of_rules(shifts, interval, r))
                         for r in rows],
        "counts": _counts(request)})


def _pending_list(request, wanted):
    page = _page(request)
    start = (page - 1) * PAGE_SIZE
    rows = list(_scoped(request).filter(status=wanted).order_by("date", "time", "id")
                [start:start + PAGE_SIZE + 1])
    local_now = _local_now(request.user.restaurant)
    return Response({
        "results": [_item(r, local_now) for r in rows[:PAGE_SIZE]],
        "next_page": page + 1 if len(rows) > PAGE_SIZE and page < MAX_PAGE else None,
        "counts": _counts(request)})


def _create(request):
    body = _body(request)
    restaurant = request.user.restaurant

    def call():
        data = _input(body)
        reservation = svc.create(restaurant, data, actor=request.user,
                                 force=_flag(body, "force"),
                                 to_pending=_flag(body, "to_pending"))
        warning = svc.duplicate_warning(restaurant, reservation.contact_phone,
                                        reservation.date, exclude_id=reservation.pk)
        return reservation, warning

    result, error = _run(request, call)
    if error:
        return error
    reservation, warning = result
    return Response({**_detail(request, reservation.pk), "warning": warning},
                    status=http.HTTP_201_CREATED)


@api_view(["GET", "POST"])
@permission_classes([RestaurantMember])
def collection_view(request):
    if request.method == "POST":
        return _create(request)
    wanted = request.query_params.get("status")
    if wanted is not None:
        if wanted not in VALID_STATUSES:
            return _bad("Estado inválido.")
        return _pending_list(request, wanted)
    raw = request.query_params.get("date")
    if raw is None:
        day = _local_now(request.user.restaurant).date()
    else:
        day = _parse_date(raw)
        if day is None:
            return _bad("Informe uma data válida (AAAA-MM-DD).")
    return _day_view(request, day)


@api_view(["GET"])
@permission_classes([RestaurantMember])
def month_view(request):
    raw = request.query_params.get("month") or ""
    try:
        if not MONTH_RE.match(raw):
            raise ValueError
        year, month = int(raw[:4]), int(raw[5:])
        first = dt.date(year, month, 1)
    except ValueError:
        return _bad("Informe um mês válido (AAAA-MM).")
    last = dt.date(year, month, calendar.monthrange(year, month)[1])
    restaurant = request.user.restaurant
    rows = (_scoped(request).filter(date__range=(first, last))
            .values("date").annotate(
                people=Sum("party_size", filter=Q(status__in=Reservation.OCCUPYING)),
                pending=Count("id", filter=Q(status=S.PENDING))))
    by_day = {row["date"]: row for row in rows}
    days = []
    for number in range(1, last.day + 1):
        day = dt.date(year, month, number)
        row = by_day.get(day)
        days.append({"date": day.isoformat(),
                     "people": (row["people"] or 0) if row else 0,
                     "pending": row["pending"] if row else 0,
                     "closed": not availability.shifts(restaurant, day)})
    return Response({"days": days})


@api_view(["GET"])
@permission_classes([RestaurantMember])
def times_view(request):
    day = _parse_date(request.query_params.get("date"))
    if day is None:
        return _bad("Informe uma data válida (AAAA-MM-DD).")
    return Response({"times": availability.allowed_times(request.user.restaurant, day,
                                                            now=timezone.now())})


@api_view(["GET", "PATCH"])
@permission_classes([RestaurantMember])
def detail_view(request, pk):
    if request.method == "GET":
        if not _scoped(request).filter(pk=pk).exists():
            return _not_found()
        return Response(_detail(request, pk))
    body = _body(request)
    _, error = _run(request, lambda: svc.update(
        pk, request.user.restaurant, _input(body), actor=request.user,
        force=_flag(body, "force"), to_pending=_flag(body, "to_pending")))
    return error or Response(_detail(request, pk))


def _action(call, takes_force=False):
    @api_view(["POST"])
    @permission_classes([RestaurantMember])
    def view(request, pk):
        extra = {"force": _flag(_body(request), "force")} if takes_force else {}
        _, error = _run(request, lambda: call(pk, request.user.restaurant,
                                              actor=request.user, **extra))
        return error or Response(_detail(request, pk))

    return view


approve_view = _action(svc.approve, takes_force=True)
decline_view = _action(svc.decline)
cancel_view = _action(svc.cancel)
complete_view = _action(svc.complete)
seen_view = _action(svc.mark_large_group_seen)

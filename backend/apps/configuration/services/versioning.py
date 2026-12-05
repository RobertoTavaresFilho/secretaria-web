"""Draft/publish lifecycle shared by every configuration area.

Every write first locks the tenant's Restaurant row, so draft and publish operations of one
restaurant run one at a time and two concurrent publishes cannot both succeed.
"""
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.audit.services import record_event
from apps.configuration.areas.base import Area, Changes, diff
from apps.configuration.models import AreaVersion
from apps.tenants.models import Restaurant

Status = AreaVersion.Status


class NoDraft(Exception):
    pass


class NothingToPublish(Exception):
    pass


class PublishRejected(Exception):
    def __init__(self, errors: list[str]):
        super().__init__(errors)
        self.errors = errors


def _versions(area: Area, restaurant):
    return area.version_model.objects.filter(restaurant=restaurant)


def _lock_restaurant(user) -> Restaurant:
    return Restaurant.objects.select_for_update().get(pk=user.restaurant_id)


def get_draft(area: Area, restaurant):
    return _versions(area, restaurant).filter(status=Status.DRAFT).first()


def published_version(area: Area, restaurant):
    return _versions(area, restaurant).filter(status=Status.PUBLISHED).first()


def changes_between(area: Area, draft, published) -> Changes:
    old = area.serialize(published) if published is not None else None
    return diff(old, area.serialize(draft), area)


def draft_changes(area: Area, restaurant) -> Changes:
    draft = get_draft(area, restaurant)
    if draft is None:
        raise NoDraft
    return changes_between(area, draft, published_version(area, restaurant))


def history(area: Area, restaurant):
    return (_versions(area, restaurant)
            .filter(status__in=(Status.PUBLISHED, Status.ARCHIVED))
            .select_related("published_by")
            .order_by("-number"))


@transaction.atomic
def start_draft(area: Area, user):
    """Return (draft, created). A new draft copies the published version, or starts empty."""
    restaurant = _lock_restaurant(user)
    draft = get_draft(area, restaurant)
    if draft is not None:
        return draft, False
    draft = area.version_model.objects.create(restaurant=restaurant, status=Status.DRAFT,
                                              created_by=user)
    published = published_version(area, restaurant)
    if published is not None:
        area.copy(published, draft)
    record_event(actor=user, tenant=restaurant, action="config.draft_created",
                 metadata={"area": area.slug})
    return draft, True


@transaction.atomic
def save_draft(area: Area, user, content: dict):
    restaurant = _lock_restaurant(user)
    draft = get_draft(area, restaurant)
    if draft is None:
        raise NoDraft
    area.write(draft, content)
    return draft


@transaction.atomic
def discard_draft(area: Area, user) -> None:
    restaurant = _lock_restaurant(user)
    draft = get_draft(area, restaurant)
    if draft is None:
        raise NoDraft
    draft.delete()
    record_event(actor=user, tenant=restaurant, action="config.draft_discarded",
                 metadata={"area": area.slug})


@transaction.atomic
def publish_draft(area: Area, user):
    restaurant = _lock_restaurant(user)
    draft = get_draft(area, restaurant)
    if draft is None:
        raise NoDraft
    errors = area.publish_errors(draft)
    if errors:
        raise PublishRejected(errors)
    previous = published_version(area, restaurant)
    changes = changes_between(area, draft, previous)
    if previous is not None and changes.is_empty:
        raise NothingToPublish

    last_number = _versions(area, restaurant).aggregate(last=Max("number"))["last"] or 0
    if previous is not None:
        # Archive first: the single-published constraint is checked per statement.
        previous.status = Status.ARCHIVED
        previous.save(update_fields=["status"])
    draft.status = Status.PUBLISHED
    draft.number = last_number + 1
    draft.published_by = user
    draft.published_at = timezone.now()
    draft.save(update_fields=["status", "number", "published_by", "published_at"])
    record_event(actor=user, tenant=restaurant, action="config.published", metadata={
        "area": area.slug,
        "previous_number": previous.number if previous is not None else None,
        "number": draft.number,
        **changes.as_dict(),
    })
    return draft

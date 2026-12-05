from django.conf import settings
from django.db import models

from apps.tenants.querysets import TenantScopedQuerySet


class AreaVersion(models.Model):
    """One version of a configuration area. Content lives on the concrete model or its children."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Rascunho"
        PUBLISHED = "published", "Publicada"
        ARCHIVED = "archived", "Arquivada"

    restaurant = models.ForeignKey("tenants.Restaurant", on_delete=models.CASCADE,
                                   related_name="+")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    number = models.PositiveIntegerField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)

    objects = TenantScopedQuerySet.as_manager()

    class Meta:
        abstract = True


def version_constraints(prefix: str) -> list[models.UniqueConstraint]:
    """At most one draft and one published version per restaurant; numbers never repeat."""
    return [
        models.UniqueConstraint(fields=["restaurant"],
                                condition=models.Q(status=AreaVersion.Status.DRAFT),
                                name=f"{prefix}_single_draft"),
        models.UniqueConstraint(fields=["restaurant"],
                                condition=models.Q(status=AreaVersion.Status.PUBLISHED),
                                name=f"{prefix}_single_published"),
        models.UniqueConstraint(fields=["restaurant", "number"],
                                condition=models.Q(number__isnull=False),
                                name=f"{prefix}_unique_number"),
    ]

from django.db import models


class Restaurant(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Ativo"
        BLOCKED = "blocked", "Bloqueado"

    name = models.CharField(max_length=180)
    slug = models.SlugField(max_length=100, unique=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name", "id")

    def __str__(self):
        return self.name

import uuid

from django.db import models

from apps.configuration.models.base import AreaVersion, version_constraints


class KnowledgeVersion(AreaVersion):
    class Meta:
        constraints = version_constraints("knowledge_version")


class KnowledgeSection(models.Model):
    class Category(models.TextChoices):
        LOCATION = "location"
        CONTACT = "contact"
        PARKING = "parking"
        PAYMENT_METHODS = "payment_methods"
        RODIZIO = "rodizio"
        ADDITIONAL_INFO = "additional_info"

    version = models.ForeignKey(KnowledgeVersion, on_delete=models.CASCADE,
                                related_name="sections")
    category = models.CharField(max_length=20, choices=Category.choices)
    text = models.TextField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["version", "category"],
                                    name="knowledge_section_unique_category"),
        ]


class FaqEntry(models.Model):
    version = models.ForeignKey(KnowledgeVersion, on_delete=models.CASCADE, related_name="faqs")
    key = models.UUIDField(default=uuid.uuid4)
    question = models.CharField(max_length=300)
    answer = models.TextField()
    position = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["version", "key"], name="knowledge_faq_unique_key"),
        ]

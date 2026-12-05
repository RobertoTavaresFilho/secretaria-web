import uuid

from django.db import transaction
from rest_framework import serializers

from apps.configuration.areas.base import Area, check_keys, register
from apps.configuration.models import FaqEntry, KnowledgeSection, KnowledgeVersion

CATEGORIES = tuple(KnowledgeSection.Category.values)
MAX_POSITION = 2_147_483_647  # PositiveIntegerField upper bound


class FaqSerializer(serializers.Serializer):
    key = serializers.UUIDField(allow_null=True, default=None)
    question = serializers.CharField(max_length=300)
    answer = serializers.CharField()
    position = serializers.IntegerField(min_value=0, max_value=MAX_POSITION, default=0)


class SectionsSerializer(serializers.Serializer):
    location = serializers.CharField(allow_blank=True, default="")
    contact = serializers.CharField(allow_blank=True, default="")
    parking = serializers.CharField(allow_blank=True, default="")
    payment_methods = serializers.CharField(allow_blank=True, default="")
    rodizio = serializers.CharField(allow_blank=True, default="")
    additional_info = serializers.CharField(allow_blank=True, default="")


class KnowledgeSerializer(serializers.Serializer):
    sections = SectionsSerializer(default=dict)
    faqs = FaqSerializer(many=True, default=list)

    def validate_faqs(self, faqs):
        known = set(FaqEntry.objects.filter(version__restaurant=self.context["restaurant"])
                    .values_list("key", flat=True))
        check_keys([faq["key"] for faq in faqs], known,
                   "Há perguntas repetidas.", "Pergunta desconhecida.")
        return faqs


class KnowledgeArea(Area):
    slug = "knowledge"
    version_model = KnowledgeVersion
    content_serializer = KnowledgeSerializer

    def serialize(self, version) -> dict:
        sections = {s.category: s.text for s in version.sections.all()}
        return {
            # All six keys, "" when empty (empty sections are not stored).
            "sections": {category: sections.get(category, "") for category in CATEGORIES},
            "faqs": [{"key": str(faq.key), "question": faq.question, "answer": faq.answer,
                      "position": faq.position}
                     for faq in version.faqs.order_by("position", "id")],
        }

    @transaction.atomic
    def write(self, version, content: dict) -> None:
        version.sections.all().delete()
        version.faqs.all().delete()
        KnowledgeSection.objects.bulk_create(
            KnowledgeSection(version=version, category=category, text=text)
            for category, text in content.get("sections", {}).items() if text.strip())
        FaqEntry.objects.bulk_create(
            FaqEntry(version=version, key=faq.get("key") or uuid.uuid4(),
                     question=faq["question"], answer=faq["answer"],
                     position=faq.get("position", index))
            for index, faq in enumerate(content.get("faqs", [])))

    def flatten(self, content: dict) -> dict[str, object]:
        flat: dict[str, object] = {
            f"section:{category}": text for category, text in content["sections"].items() if text}
        for faq in content["faqs"]:
            flat[f"faq:{faq['key']}"] = (faq["question"], faq["answer"], faq["position"])
        return flat


register(KnowledgeArea())

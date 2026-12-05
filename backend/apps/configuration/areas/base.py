from dataclasses import asdict, dataclass

from django.http import Http404
from rest_framework import serializers


@dataclass(frozen=True)
class Changes:
    added: int
    changed: int
    removed: int

    def as_dict(self) -> dict[str, int]:
        return asdict(self)

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.changed or self.removed)


class Area:
    """A versioned configuration area. Subclasses describe how content is stored and checked."""

    slug: str
    version_model: type
    content_serializer: type  # DRF serializer validating the whole content sent in a PUT

    def serialize(self, version) -> dict:
        raise NotImplementedError

    def serialize_published(self, version) -> dict:
        """Content as exposed to readers of the published version; areas may enrich it."""
        return self.serialize(version)

    def write(self, version, content: dict) -> None:
        """Replace the whole content of a draft with already validated content."""
        raise NotImplementedError

    def copy(self, source, target) -> None:
        self.write(target, self.serialize(source))

    def flatten(self, content: dict) -> dict[str, object]:
        """Map serialized content to comparable {key: value} pairs used by diff()."""
        raise NotImplementedError

    def publish_errors(self, version) -> list[str]:
        return []

    def warnings(self, version) -> list[str]:
        return []


AREAS: dict[str, Area] = {}


def register(area: Area) -> Area:
    AREAS[area.slug] = area
    return area


def get_area(slug: str) -> Area:
    try:
        return AREAS[slug]
    except KeyError:
        raise Http404("Área de configuração desconhecida.") from None


def diff(old: dict | None, new: dict, area: Area) -> Changes:
    before = area.flatten(old) if old is not None else {}
    after = area.flatten(new)
    return Changes(
        added=sum(1 for key in after if key not in before),
        changed=sum(1 for key in after if key in before and before[key] != after[key]),
        removed=sum(1 for key in before if key not in after),
    )


def check_keys(keys: list, known: set, repeated: str, unknown: str) -> None:
    """Keys are UUIDs where None means new; each must be unique and already owned by the tenant.

    `repeated` and `unknown` are the full messages, so each noun gets its own gender and number
    (e.g. "Há categorias repetidas.", "Item desconhecido.").
    """
    keys = [key for key in keys if key is not None]
    if len(keys) != len(set(keys)):
        raise serializers.ValidationError(repeated)
    if not set(keys) <= known:
        raise serializers.ValidationError(unknown)

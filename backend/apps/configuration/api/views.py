from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.configuration.areas.base import get_area
from apps.configuration.services import versioning
from apps.configuration.services.clock import local_today
from apps.configuration.services.read import national_holidays
from apps.tenants.permissions import CanManageRestaurantSettings, CanViewConfiguration

NO_DRAFT = {"detail": "Não há rascunho para esta área."}


def _author(user):
    return (user.full_name or user.email) if user is not None else None


def _version_info(version):
    return {
        "number": version.number,
        "published_at": version.published_at,
        "published_by": _author(version.published_by),
    }


def _draft_payload(area, draft, restaurant):
    published = versioning.published_version(area, restaurant)
    return {
        "content": area.serialize(draft),
        "changes": versioning.changes_between(area, draft, published).as_dict(),
        "warnings": area.warnings(draft),
    }


@api_view(["GET"])
@permission_classes([CanViewConfiguration])
def area_view(request, area):
    area = get_area(area)
    restaurant = request.user.restaurant
    published = versioning.published_version(area, restaurant)
    return Response({
        "published": area.serialize_published(published) if published is not None else None,
        "version": _version_info(published) if published is not None else None,
        "has_draft": versioning.get_draft(area, restaurant) is not None,
    })


@api_view(["GET"])
@permission_classes([CanViewConfiguration])
def holidays_view(request):
    try:
        year = int(request.query_params.get("year", ""))
        if not 1900 <= year <= 2200:
            raise ValueError
    except ValueError:
        year = local_today(request.user.restaurant).year
    return Response([{"date": day.isoformat(), "name": holiday.name, "kind": holiday.kind}
                     for day, holiday in national_holidays(year).items()])


@api_view(["GET", "POST", "PUT", "DELETE"])
@permission_classes([CanManageRestaurantSettings])
def draft_view(request, area):
    area = get_area(area)
    user = request.user
    code = status.HTTP_200_OK
    try:
        if request.method == "GET":
            draft = versioning.get_draft(area, user.restaurant)
            if draft is None:
                raise versioning.NoDraft
        elif request.method == "POST":
            draft, created = versioning.start_draft(area, user)
            if created:
                code = status.HTTP_201_CREATED
        elif request.method == "PUT":
            serializer = area.content_serializer(
                data=request.data, context={"restaurant": user.restaurant})
            serializer.is_valid(raise_exception=True)
            draft = versioning.save_draft(area, user, serializer.validated_data)
        else:
            versioning.discard_draft(area, user)
            return Response(status=status.HTTP_204_NO_CONTENT)
    except versioning.NoDraft:
        return Response(NO_DRAFT, status=status.HTTP_404_NOT_FOUND)
    return Response(_draft_payload(area, draft, user.restaurant), status=code)


@api_view(["POST"])
@permission_classes([CanManageRestaurantSettings])
def publish_view(request, area):
    area = get_area(area)
    try:
        version = versioning.publish_draft(area, request.user)
    except versioning.NoDraft:
        return Response(NO_DRAFT, status=status.HTTP_404_NOT_FOUND)
    except versioning.NothingToPublish:
        return Response({"detail": "Não há alterações para publicar.", "errors": []},
                        status=status.HTTP_400_BAD_REQUEST)
    except versioning.PublishRejected as exc:
        return Response({"detail": "Corrija os itens abaixo antes de publicar.",
                         "errors": exc.errors}, status=status.HTTP_400_BAD_REQUEST)
    return Response({"number": version.number})


@api_view(["GET"])
@permission_classes([CanManageRestaurantSettings])
def version_list_view(request, area):
    area = get_area(area)
    return Response([
        {**_version_info(version), "status": version.status}
        for version in versioning.history(area, request.user.restaurant)
    ])


@api_view(["GET"])
@permission_classes([CanManageRestaurantSettings])
def version_detail_view(request, area, number):
    area = get_area(area)
    version = get_object_or_404(versioning.history(area, request.user.restaurant), number=number)
    return Response({**_version_info(version), "content": area.serialize(version)})

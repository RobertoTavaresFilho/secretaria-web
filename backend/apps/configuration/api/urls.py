from django.urls import path, register_converter

from apps.configuration.api import menu_availability, status, views


class AreaConverter:
    """Only the four E2 areas reach the views; anything else is a plain 404."""

    regex = "hours|reservation-rules|menu|knowledge"

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value


register_converter(AreaConverter, "area")

# Area-specific routes (e.g. hours/holidays/, menu/items/<uuid>/availability/, status/) go in
# this list, which is matched before the generic <area:area>/ patterns below.
specific_urlpatterns = [
    path("status/", status.status_view, name="config-status"),
    path("hours/holidays/", views.holidays_view, name="config-hours-holidays"),
    path("menu/items/<uuid:item_key>/availability/", menu_availability.availability_view,
         name="config-menu-availability"),
]

area_urlpatterns = [
    path("<area:area>/", views.area_view, name="config-area"),
    path("<area:area>/draft/", views.draft_view, name="config-draft"),
    path("<area:area>/publish/", views.publish_view, name="config-publish"),
    path("<area:area>/versions/", views.version_list_view, name="config-versions"),
    path("<area:area>/versions/<int:number>/", views.version_detail_view,
         name="config-version-detail"),
]

urlpatterns = specific_urlpatterns + area_urlpatterns

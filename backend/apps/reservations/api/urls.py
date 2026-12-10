from django.urls import path

from apps.reservations.api import views

urlpatterns = [
    path("", views.collection_view, name="reservations"),
    path("month/", views.month_view, name="reservations-month"),
    path("times/", views.times_view, name="reservations-times"),
    path("<int:pk>/", views.detail_view, name="reservation"),
    path("<int:pk>/approve/", views.approve_view, name="reservation-approve"),
    path("<int:pk>/decline/", views.decline_view, name="reservation-decline"),
    path("<int:pk>/cancel/", views.cancel_view, name="reservation-cancel"),
    path("<int:pk>/complete/", views.complete_view, name="reservation-complete"),
    path("<int:pk>/seen/", views.seen_view, name="reservation-seen"),
]

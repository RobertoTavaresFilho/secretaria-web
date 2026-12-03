from django.urls import path

from apps.identity.api import views

urlpatterns = [
    path("csrf/", views.csrf_view, name="csrf"),
    path("login/", views.login_view, name="login"),
    path("me/", views.me_view, name="me"),
    path("logout/", views.logout_view, name="logout"),
    path("invitations/", views.create_invitation_view, name="invitation-create"),
    path("invitations/accept/", views.accept_invitation_view, name="invitation-accept"),
    path("password-reset/", views.password_reset_view, name="password-reset"),
    path(
        "password-reset/confirm/",
        views.password_reset_confirm_view,
        name="password-reset-confirm",
    ),
]

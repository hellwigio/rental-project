from django.urls import path

from . import views

urlpatterns = [
    path("register/", views.Register.as_view(), name="user-register"),
    path("login/", views.Login.as_view(), name="user-login"),
    path("token/refresh/", views.RefreshTokenView.as_view(), name="token-refresh"),
    path("logout/", views.Logout.as_view(), name="user-logout"),
    path("me/", views.Me.as_view(), name="user-me"),
    path("me/password/", views.ChangePassword.as_view(), name="user-change-password"),
    path("landlord/", views.BecomeLandlord.as_view(), name="user-become-landlord"),
]

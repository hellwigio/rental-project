from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .serializers import (
    LogoutSerializer,
    PasswordChangeSerializer,
    ProfileUpdateSerializer,
    Registration,
    UserProfileSerializer,
)


class Register(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "register"

    # Регистрация нового пользователя (автоматически добавляется в группу renter).
    @extend_schema(request=Registration, responses={201: Registration}, tags=["Users"])
    def post(self, request):
        serializer = Registration(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save()
        except IntegrityError as exc:
            raise ValidationError({"email": "Email already registered."}) from exc
        return Response(serializer.data, status=201)


# Вход по email и паролю: возвращает пару JWT-токенов (access и refresh).
@extend_schema(tags=["Users"])
class Login(TokenObtainPairView):
    throttle_scope = "login"


# Обновление access-токена по refresh-токену (ротация и отзыв старого).
@extend_schema(tags=["Users"])
class RefreshTokenView(TokenRefreshView):
    throttle_scope = "token_refresh"


class Logout(APIView):
    # Выход из системы: отправляет refresh-токен текущего пользователя в blacklist.
    @extend_schema(request=LogoutSerializer, responses={204: None}, tags=["Users"])
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            token = RefreshToken(serializer.validated_data["refresh"])
        except TokenError as exc:
            raise ValidationError({"refresh": "Invalid or expired token."}) from exc
        if str(token.get("user_id")) != str(request.user.pk):
            raise PermissionDenied("Token does not belong to the authenticated user.")
        token.blacklist()
        return Response(status=204)


class Me(APIView):
    # Возвращает профиль текущего авторизованного пользователя и список ролей.
    @extend_schema(responses=UserProfileSerializer, tags=["Users"])
    def get(self, request):
        return Response(UserProfileSerializer(request.user).data)

    # Частично обновляет профиль текущего пользователя (например, имя).
    @extend_schema(request=ProfileUpdateSerializer, responses=UserProfileSerializer, tags=["Users"])
    def patch(self, request):
        serializer = ProfileUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserProfileSerializer(request.user).data)


class ChangePassword(APIView):
    # Меняет пароль и отзывает все действующие refresh-токены пользователя.
    @extend_schema(request=PasswordChangeSerializer, responses={204: None}, tags=["Users"])
    @transaction.atomic
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = request.user
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        live_tokens = OutstandingToken.objects.filter(user=user, expires_at__gt=timezone.now())
        BlacklistedToken.objects.bulk_create(
            [BlacklistedToken(token=token) for token in live_tokens],
            ignore_conflicts=True,
        )
        return Response(status=204)


class BecomeLandlord(APIView):
    # Добавляет пользователю роль landlord для создания и управления объявлениями.
    @extend_schema(request=None, responses={204: None}, tags=["Users"])
    def post(self, request):
        group, _ = Group.objects.get_or_create(name="landlord")
        request.user.groups.add(group)
        return Response(status=204)

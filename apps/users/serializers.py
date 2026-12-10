from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import User


class Registration(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    class Meta:
        model = User
        fields = ["id", "name", "email", "password"]
        read_only_fields = ["id"]

    # Проверяет надежность пароля встроенными валидаторами Django.
    def validate(self, attrs):
        validate_password(attrs["password"], User(name=attrs["name"], email=attrs["email"]))
        return attrs

    # Создает пользователя через UserManager (хеширование пароля и группа renter).
    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserProfileSerializer(serializers.ModelSerializer):
    groups = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")

    class Meta:
        model = User
        fields = ["id", "name", "email", "groups", "date_joined", "last_login"]
        read_only_fields = ["id", "name", "email", "groups", "date_joined", "last_login"]


class ProfileUpdateSerializer(serializers.ModelSerializer):
    name = serializers.CharField(max_length=150, allow_blank=False)

    class Meta:
        model = User
        fields = ["name"]


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)

    # Проверяет текущий пароль перед сменой.
    def validate_old_password(self, value):
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    # Проверяет надежность нового пароля валидаторами Django.
    def validate_new_password(self, value):
        validate_password(value, self.context["request"].user)
        return value


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()

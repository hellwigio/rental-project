from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import User


class Registration(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    class Meta:
        model = User
        fields = ["id", "name", "email", "password"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        validate_password(attrs["password"], User(name=attrs["name"], email=attrs["email"]))
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserProfileSerializer(serializers.ModelSerializer):
    groups = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")

    class Meta:
        model = User
        fields = ["id", "name", "email", "groups", "date_joined", "last_login"]
        read_only_fields = ["id", "name", "email", "groups", "date_joined", "last_login"]


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()

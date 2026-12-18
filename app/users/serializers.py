from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import User

ALLOWED_DOMAINS = {"schools.nyc.gov", "nycstudents.net"}
class UserSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="username")

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = User
        fields = ["id", "name", "email", "role", "image_url", "verified"]


class SignUpSerializer(serializers.ModelSerializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = User
        fields = ["username", "email", "password"]

    def validate_email(self, value: str) -> str:
        value = value.strip().lower()
        domain = value.rsplit("@", 1)[-1]

        if domain not in ALLOWED_DOMAINS:
            raise serializers.ValidationError("bad email")

        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("user already exists", code="unique")

        return value

    def validate_password(self, value: str) -> str:
        validate_password(value)  # Django's password rules
        return value

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class SignInSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)

    def validate_email(self, value: str) -> str:
        return value.strip().lower()

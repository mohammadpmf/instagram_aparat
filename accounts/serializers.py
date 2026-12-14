from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from rest_framework import serializers

from instagram.models import UserProfile

from .models import CustomUser


class RegisterSerializer(serializers.ModelSerializer):
    username = serializers.CharField(
        max_length=UserProfile._meta.get_field("username").max_length,
    )
    phone_number = serializers.RegexField(
        regex=r"^\+?[0-9]{7,14}$",
        max_length=CustomUser._meta.get_field("phone_number").max_length,
        write_only=True,
    )
    password = serializers.CharField(
        write_only=True, trim_whitespace=False, max_length=128
    )

    class Meta:
        model = CustomUser
        fields = ["id", "username", "phone_number", "password"]
        read_only_fields = ["id"]

    def validate_username(self, value):
        username = CustomUser.normalize_username(value)
        if len(username) > self.fields["username"].max_length:
            raise serializers.ValidationError("The normalized username is too long.")
        UnicodeUsernameValidator()(username)
        return username

    def validate_phone_number(self, phone):
        national = phone.removeprefix("+").removeprefix("00")
        if national.startswith("989") and len(national) == 12:
            return "0" + national[2:]
        return phone

    def validate(self, attrs):
        username = attrs["username"]
        phone_number = attrs["phone_number"]
        self.check_availability(username, phone_number)
        user = CustomUser(username=username, phone_number=phone_number)
        try:
            validate_password(attrs["password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages}) from exc
        return attrs

    @staticmethod
    def check_availability(username, phone_number):
        errors = {}
        if (
            CustomUser.objects.filter(username=username).exists()
            or UserProfile.objects.filter(username=username).exists()
        ):
            errors["username"] = "This username is already in use."
        phone_numbers = [phone_number]
        if phone_number.startswith("09") and len(phone_number) == 11:
            international = f"98{phone_number[1:]}"
            phone_numbers.extend([international, f"+{international}", f"00{international}"])
        if CustomUser.objects.filter(phone_number__in=phone_numbers).exists():
            errors["phone_number"] = "This phone number is already in use."
        if errors:
            raise serializers.ValidationError(errors)


class VerifyRegistrationSerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    otp = serializers.RegexField(r"^[0-9]{6}$", min_length=6, max_length=6, write_only=True)


def create_verified_account(details):
    username, phone_number = details["username"], details["phone_number"]
    RegisterSerializer.check_availability(username, phone_number)
    try:
        with transaction.atomic():
            user = CustomUser.objects.create(**details)
            UserProfile.objects.create(user=user, username=user.username)
    except IntegrityError:
        RegisterSerializer.check_availability(username, phone_number)
        raise
    return user

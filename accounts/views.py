import json
import logging

from django.conf import settings
from django.db import transaction
from drf_spectacular.utils import extend_schema, inline_serializer
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from rest_framework import serializers, status
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .otp import (
    CHALLENGE_PREFIX,
    OTP_TTL,
    RESEND_COOLDOWN,
    redis_client,
    start_registration,
    verify_registration,
)
from .serializers import (
    RegisterSerializer,
    VerifyRegistrationSerializer,
    create_verified_account,
)
from .tasks import send_registration_code, send_welcome_sms

logger = logging.getLogger(__name__)


class RegisterView(GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer

    @extend_schema(
        summary="Request a registration code by SMS",
        responses={
            202: inline_serializer(
                name="RegistrationChallenge",
                fields={
                    "challenge_id": serializers.UUIDField(),
                    "expires_in": serializers.IntegerField(),
                },
            ),
        },
    )
    def post(self, request):
        if not settings.KAVENEGAR_API_KEY or not settings.KAVENEGAR_OTP_TEMPLATE:
            return Response(
                {"detail": "Registration SMS is unavailable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            challenge_id = start_registration(serializer.validated_data)
        except RedisError:
            logger.warning("Redis unavailable while starting registration.")
            return Response(
                {"detail": "Registration is temporarily unavailable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if challenge_id is None:
            return Response(
                {"detail": "Wait before requesting another code."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(RESEND_COOLDOWN)},
            )
        try:
            send_registration_code.apply_async(args=[challenge_id], expires=OTP_TTL)
        except (OperationalError, RedisError):
            logger.warning("Could not queue registration SMS.")
            try:
                redis_client().delete(CHALLENGE_PREFIX + challenge_id)
            except RedisError:
                logger.warning("Could not discard the unsent registration challenge.")
            return Response(
                {"detail": "Registration SMS is temporarily unavailable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(
            {"challenge_id": challenge_id, "expires_in": OTP_TTL},
            status=status.HTTP_202_ACCEPTED,
        )


class VerifyRegistrationView(GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = VerifyRegistrationSerializer

    @extend_schema(
        summary="Verify a registration code and create the account",
        responses={201: RegisterSerializer},
    )
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = verify_registration(
                str(serializer.validated_data["challenge_id"]),
                serializer.validated_data["otp"],
            )
        except RedisError:
            logger.warning("Redis unavailable while verifying registration.")
            return Response(
                {"detail": "Registration is temporarily unavailable."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if result[0] == 2:
            return Response(
                {"detail": "Incorrect code.", "attempts_remaining": result[1]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if result[0] != 1:
            return Response(
                {"detail": "Code expired or invalidated. Request a new code."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user = create_verified_account(json.loads(result[1]))
        transaction.on_commit(lambda: send_welcome_sms.delay(user.pk), robust=True)
        return Response(RegisterSerializer(user).data, status=status.HTTP_201_CREATED)

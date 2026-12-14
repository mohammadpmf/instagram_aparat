import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from celery import shared_task
from django.conf import settings
from redis.exceptions import RedisError

from .models import CustomUser
from .otp import CHALLENGE_PREFIX, otp_code, redis_client


class TemporarySmsError(Exception):
    pass


def kavenegar_request(endpoint, **fields):
    if not settings.KAVENEGAR_API_KEY:
        raise RuntimeError("Kavenegar API key is not configured.")
    api_key = quote(settings.KAVENEGAR_API_KEY, safe="")
    request = Request(
        f"https://api.kavenegar.com/v1/{api_key}/{endpoint}.json",
        data=urlencode(fields).encode(),
        method="POST",
    )
    try:
        with urlopen(request, timeout=8) as response:
            status = int(json.load(response)["return"]["status"])
    except HTTPError as exc:
        status = exc.code
    except (URLError, TimeoutError, ValueError, KeyError, TypeError):
        raise TemporarySmsError("Kavenegar could not be reached or returned an invalid response.") from None
    if status in (409, 429) or status >= 500:
        raise TemporarySmsError(f"Kavenegar temporary error ({status}).")
    if status != 200:
        raise RuntimeError(f"Kavenegar rejected the SMS ({status}).")


def send_message(phone, message):
    fields = {"receptor": phone, "message": message}
    if settings.KAVENEGAR_SENDER:
        fields["sender"] = settings.KAVENEGAR_SENDER
    kavenegar_request("sms/send", **fields)


@shared_task(autoretry_for=(TemporarySmsError, RedisError), retry_backoff=5, max_retries=3)
def send_registration_code(challenge_id):
    details = redis_client().hget(CHALLENGE_PREFIX + challenge_id, "details")
    if details is None:
        return
    kavenegar_request(
        "verify/lookup",
        receptor=json.loads(details)["phone_number"],
        template=settings.KAVENEGAR_OTP_TEMPLATE,
        token=otp_code(challenge_id),
        type="sms",
    )


@shared_task(autoretry_for=(TemporarySmsError,), retry_backoff=10, max_retries=3)
def send_welcome_sms(user_id):
    phone = CustomUser.objects.filter(pk=user_id).values_list("phone_number", flat=True).first()
    if phone:
        send_message(phone, "به اینستاکلون خوش آمدید! ثبت‌نام شما انجام شد.")


@shared_task(autoretry_for=(TemporarySmsError,), retry_backoff=10, max_retries=3)
def send_post_review_sms(post_id):
    phone = settings.POST_MODERATOR_PHONE_NUMBER
    if phone:
        send_message(
            phone, f"پست شمارهٔ {post_id} در اینستاکلون در انتظار بررسی است."
        )

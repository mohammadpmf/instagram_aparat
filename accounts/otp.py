import json
from functools import lru_cache
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.utils.crypto import salted_hmac
from redis import Redis

OTP_TTL = 300 # 5 * 60
RESEND_COOLDOWN = 60
MAX_ATTEMPTS = 3
CHALLENGE_PREFIX = "instaclone:registration:challenge:"


START = """
if redis.call("EXISTS", KEYS[1]) == 1 then
    return 0
end
local previous = redis.call("GET", KEYS[2])
if previous then
    redis.call("DEL", previous)
end
redis.call("HSET", KEYS[3], "details", ARGV[1], "digest", ARGV[2], "attempts", 0)
redis.call("EXPIRE", KEYS[3], ARGV[3])
redis.call("SET", KEYS[2], KEYS[3], "EX", ARGV[3])
redis.call("SET", KEYS[1], "1", "EX", ARGV[4])
return 1
"""

VERIFY = """
local digest = redis.call("HGET", KEYS[1], "digest")
if not digest then
    return {0}
end
if digest == ARGV[1] then
    local details = redis.call("HGET", KEYS[1], "details")
    redis.call("DEL", KEYS[1])
    return {1, details}
end
local remaining = tonumber(ARGV[2]) - redis.call("HINCRBY", KEYS[1], "attempts", 1)
if remaining <= 0 then
    redis.call("DEL", KEYS[1])
    return {0}
end
return {2, remaining}
"""


@lru_cache(maxsize=1)
def redis_client():
    return Redis.from_url(
        settings.REDIS_URL, decode_responses=True, socket_connect_timeout=3, socket_timeout=3
    )


def otp_code(challenge_id):
    digest = salted_hmac("registration.code", challenge_id, algorithm="sha256").hexdigest()
    return f"{int(digest, 16) % 1_000_000:06d}"


def otp_digest(challenge_id, code):
    return salted_hmac(
        "registration.verify", f"{challenge_id}:{code}", algorithm="sha256"
    ).hexdigest()


def start_registration(details):
    challenge_id = str(uuid4())
    phone_key = salted_hmac(
        "registration.phone", details["phone_number"], algorithm="sha256"
    ).hexdigest()
    pending = {
        "username": details["username"],
        "phone_number": details["phone_number"],
        "password": make_password(details["password"]),
    }
    created = redis_client().eval(
        START,
        3,
        f"instaclone:registration:cooldown:{phone_key}",
        f"instaclone:registration:active:{phone_key}",
        CHALLENGE_PREFIX + challenge_id,
        json.dumps(pending),
        otp_digest(challenge_id, otp_code(challenge_id)),
        OTP_TTL,
        RESEND_COOLDOWN,
    )
    return challenge_id if created else None


def verify_registration(challenge_id, code):
    return redis_client().eval(
        VERIFY,
        1,
        CHALLENGE_PREFIX + challenge_id,
        otp_digest(challenge_id, code),
        MAX_ATTEMPTS,
    )

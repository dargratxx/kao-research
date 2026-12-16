import hashlib
import logging

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger("security")

LOCKED_MESSAGE = "Слишком много неудачных попыток входа. Попробуйте снова через {minutes} мин."


def client_ip(request):
    if settings.TRUST_X_FORWARDED_FOR:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded.strip():
            return forwarded.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "") or "unknown"


def _key(kind, value):
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return f"ratelimit:{kind}:{digest}"


def is_limited(kind, value, limit):
    return cache.get(_key(kind, value), 0) >= limit


def hit(kind, value, window):
    key = _key(kind, value)
    if cache.add(key, 1, window):
        return 1
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, window)
        return 1


def reset(kind, value):
    cache.delete(_key(kind, value))


def login_username(request):
    return (request.POST.get("username") or "").strip().lower()


def locked_message():
    return LOCKED_MESSAGE.format(minutes=settings.LOGIN_LOCKOUT_SECONDS // 60)


def login_locked(request):
    username, ip = login_username(request), client_ip(request)
    locked = (is_limited("login-user", username, settings.LOGIN_MAX_ATTEMPTS)
              or is_limited("login-ip", ip, settings.LOGIN_MAX_ATTEMPTS_PER_IP))
    if locked:
        logger.warning("Вход заблокирован после неудачных попыток: пользователь %r, адрес %s", username, ip)
    return locked


def login_failed(request):
    username, ip = login_username(request), client_ip(request)
    window = settings.LOGIN_LOCKOUT_SECONDS
    if username:
        hit("login-user", username, window)
    hit("login-ip", ip, window)


def login_succeeded(request):
    reset("login-user", login_username(request))

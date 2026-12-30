"""Idempotency keys: the same user action is done once, however many times it arrives.

The web app sends an ``Idempotency-Key`` header (a fresh UUID per action) with every POST
and PATCH. For a signed-in caller, the first successful JSON answer is kept in the cache
for 24 hours under caller + key + path, and a repeat gets that answer back instead of
running the view again. A repeat that arrives while the first is still running gets 409.

Kept small and safe on purpose: only 2xx JSON answers are stored, nothing streams through
it, and when the cache is down every request simply runs as it would without the header.
"""
import hashlib

from django.core.cache import cache
from django.http import HttpResponse, JsonResponse

HEADER = "Idempotency-Key"
TTL = 24 * 60 * 60
LOCK_TTL = 120
MAX_BYTES = 256 * 1024
METHODS = {"POST", "PATCH"}
SKIP_PREFIXES = ("/api/v1/accounts/",)  # sign-in answers carry tokens: never keep them


def _caller(request):
    auth = request.headers.get("Authorization", "")
    if auth:
        return "a:" + auth
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return f"u:{user.pk}"
    return ""


class IdempotencyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        key = request.headers.get(HEADER, "").strip()
        if request.method not in METHODS or not key or len(key) > 128 or request.path.startswith(SKIP_PREFIXES):
            return self.get_response(request)
        caller = _caller(request)
        if not caller:
            return self.get_response(request)

        digest = hashlib.sha256(f"{caller}|{key}|{request.path}".encode()).hexdigest()
        done_key = f"idem:{digest}"
        lock_key = f"idem-lock:{digest}"

        stored = cache.get(done_key)
        if stored:
            replay = HttpResponse(stored["body"], status=stored["status"], content_type=stored["type"])
            replay["Idempotent-Replayed"] = "true"
            return replay

        locked = cache.add(lock_key, 1, LOCK_TTL)
        if locked is False:  # None means the cache is down: run the request as usual
            return JsonResponse(
                {"detail": "This request is already being handled.", "code": "duplicate_request"},
                status=409,
            )
        try:
            response = self.get_response(request)
            content_type = response.get("Content-Type", "")
            if (
                200 <= response.status_code < 300
                and not getattr(response, "streaming", False)
                and "application/json" in content_type
                and len(response.content) <= MAX_BYTES
            ):
                cache.set(
                    done_key,
                    {"status": response.status_code, "body": response.content, "type": content_type},
                    TTL,
                )
        finally:
            if locked:
                cache.delete(lock_key)
        return response

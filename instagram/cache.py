from hashlib import sha256
from uuid import uuid4

from django.core.cache import cache, caches
from django.db import transaction
from rest_framework.response import Response

PUBLIC_CACHE_VERSION = "instagram:public:version"
PUBLIC_CACHE_TTL = 60


def invalidate_public_cache(sender, using, **kwargs):
    transaction.on_commit(
        lambda: cache.set(PUBLIC_CACHE_VERSION, uuid4().hex, timeout=None),
        using=using,
        robust=True,
    )


class PublicReadCacheMixin:
    def list(self, request, *args, **kwargs):
        return self.cached_read(request, super().list, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        return self.cached_read(request, super().retrieve, *args, **kwargs)

    def cached_read(self, request, handler, *args, **kwargs):
        if request.user.is_authenticated or request.query_params.keys() - {"page", "format"}:
            return handler(request, *args, **kwargs)

        version = cache.get_or_set(PUBLIC_CACHE_VERSION, lambda: uuid4().hex, timeout=None)
        uri = sha256(request.build_absolute_uri().encode()).hexdigest()
        key = f"instagram:public:{version}:{uri}"
        responses = caches["public_responses"]
        data = responses.get(key)
        if data is not None:
            return Response(data)
        response = handler(request, *args, **kwargs)
        if response.status_code == 200:
            responses.set(key, response.data, PUBLIC_CACHE_TTL)
        return response

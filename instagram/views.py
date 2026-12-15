from mimetypes import guess_type
from urllib.parse import quote

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, HttpResponse, HttpResponseNotFound
from django.views.decorators.cache import never_cache
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action, api_view, authentication_classes
from rest_framework.decorators import permission_classes, throttle_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.viewsets import ModelViewSet
from django.db.models import Prefetch, Q
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework import status

from .cache import PublicReadCacheMixin
from .models import UserProfile, Post, Comment, Image
from .serializers import (
    UserProfileSerializer,
    UserProfileUpdateSerializer,
    PostReadSerializer,
    PostWriteSerializer,
)
from .permissions import IsOwnerOrReadOnly, IsProfileOwner


@extend_schema_view(
    list=extend_schema(
        summary="User List",
        description="Returns a list of all users",
        responses={status.HTTP_200_OK: UserProfileSerializer(many=True)},
    ),
    retrieve=extend_schema(
        summary="Retrieve a user",
        responses={status.HTTP_200_OK: UserProfileSerializer},
    ),
    create=extend_schema(
        summary="Create a user",
        request=UserProfileSerializer,
        responses={status.HTTP_201_CREATED: UserProfileSerializer},
    ),
    update=extend_schema(
        summary="Update your profile and upload a profile picture",
        request={"multipart/form-data": UserProfileUpdateSerializer},
        responses={status.HTTP_200_OK: UserProfileSerializer},
    ),
    partial_update=extend_schema(
        summary="Edit your profile or upload a profile picture",
        request={"multipart/form-data": UserProfileUpdateSerializer},
        responses={status.HTTP_200_OK: UserProfileSerializer},
    ),
    destroy=extend_schema(
        summary="Delete a user",
        responses={status.HTTP_204_NO_CONTENT: None},
    ),
)
class UserProfileViewSet(PublicReadCacheMixin, ModelViewSet):
    serializer_class = UserProfileSerializer
    queryset = UserProfile.objects.filter(is_active=True).select_related("user")
    permission_classes = [IsOwnerOrReadOnly]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_permissions(self):
        if self.action in ("update", "partial_update"):
            return [IsProfileOwner()]
        return super().get_permissions()

    def get_serializer_class(self):
        if self.action in ("update", "partial_update"):
            return UserProfileUpdateSerializer
        return super().get_serializer_class()

def _post_multipart_schema(required_images: bool = True):
    # اگر required_images برابر True باشد، فیلد images اجباری است
    schema = {
        "multipart/form-data": {
            "type": "object",
            "properties": {
                "caption": {"type": "string"},
                "images": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": Post.MAX_IMAGES,
                    "items": {"type": "string", "format": "binary"},
                },
            },
        }
    }
    if required_images:
        schema["multipart/form-data"]["required"] = ["images"]
    return schema


@extend_schema_view(
    create=extend_schema(request=_post_multipart_schema(required_images=True)),
    update=extend_schema(request=_post_multipart_schema(required_images=True)),
    partial_update=extend_schema(request=_post_multipart_schema(required_images=False)),
)
class PostViewSet(PublicReadCacheMixin, ModelViewSet):
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    permission_classes = [IsOwnerOrReadOnly]

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return PostWriteSerializer
        return PostReadSerializer

    def get_queryset(self):
        comments_qs = Comment.objects.select_related("user__user")
        likes_qs = UserProfile.objects.select_related("user")
        queryset = (
            Post.objects.filter(is_active=True)
            .order_by("pk")
            .select_related("user__user")
            .prefetch_related(
                "images",
                Prefetch("comments", queryset=comments_qs),
                Prefetch("likes", queryset=likes_qs),
            )
        )
        if self.action == "mine":
            return queryset.filter(user_id=self.request.user.pk)

        visibility = Q(is_approved=True)
        if self.action != "list" and self.request.user.is_authenticated:
            visibility |= Q(user_id=self.request.user.pk)
        queryset = queryset.filter(visibility)
        if self.action in ("update", "partial_update", "destroy"):
            queryset = queryset.select_for_update(of=("self",))
        return queryset

    @action(detail=False, permission_classes=[IsAuthenticated])
    def mine(self, request):
        page = self.paginate_queryset(self.get_queryset())
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(self.get_queryset(), many=True).data)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)


@never_cache
@api_view(["GET", "HEAD"])
@authentication_classes([JWTAuthentication, SessionAuthentication])
@permission_classes([AllowAny])
@throttle_classes([])
def post_image(request, filename):
    images = Image.objects.filter(image=f"images/{filename}")
    visible = Q(post__is_active=True, post__is_approved=True)
    can_moderate = request.user.is_staff and (
        request.user.has_perm("instagram.view_post")
        or request.user.has_perm("instagram.change_post")
    )
    if not can_moderate:
        if request.user.is_authenticated:
            visible |= Q(post__is_active=True, post__user_id=request.user.pk)
        images = images.filter(visible)

    if not images.exists():
        return HttpResponseNotFound()

    content_type = guess_type(filename)[0] or ""
    if not content_type.startswith("image/"):
        content_type = "application/octet-stream"
    if settings.DEBUG:
        storage = Image._meta.get_field("image").storage
        try:
            return FileResponse(
                storage.open(f"images/{filename}"), content_type=content_type
            )
        except FileNotFoundError:
            return HttpResponseNotFound()

    response = HttpResponse(content_type=content_type)
    response["X-Accel-Redirect"] = f"/_post_media/{quote(filename)}"
    return response

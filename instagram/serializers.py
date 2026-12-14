from django.conf import settings
from django.db import transaction
from rest_framework import serializers

from accounts.tasks import send_post_review_sms

from .models import UserProfile, Post, Image, Comment


class BriefUserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserProfile
        fields = [
            "id",
            "profile_username",
            "profile_picture",
        ]

    id = serializers.IntegerField(source="user.id")
    profile_username = serializers.CharField(source="username")


class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserProfile
        fields = [
            "first_name",
            "last_name",
            "email",
            "bio",
            "profile_picture",
            "username",
            "profile_username",
        ]

    first_name = serializers.CharField(source="user.first_name")
    last_name = serializers.CharField(source="user.last_name")
    email = serializers.CharField(source="user.email")
    username = serializers.CharField(source="user.username")
    profile_username = serializers.CharField(source="username")


class ImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Image
        fields = [
            "id",
            "image",
        ]


class CommentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Comment
        fields = [
            "id",
            "text",
            "user",
        ]

    user = BriefUserProfileSerializer()


class PostReadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Post
        fields = [
            "id",
            "user",
            "caption",
            "is_approved",
            "likes_count",
            "likes",
            "images",
            "comments",
        ]

    user = UserProfileSerializer()
    likes_count = serializers.SerializerMethodField()
    likes = BriefUserProfileSerializer(many=True)
    images = ImageSerializer(many=True)
    comments = CommentSerializer(many=True)

    def get_likes_count(self, instance: Post):
        return instance.likes.count()


class PostWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Post
        fields = ["id", "caption", "images"]

    images = serializers.ListField(
        child=serializers.ImageField(),
        write_only=True,
        required=False,
        max_length=Post.MAX_IMAGES,
    )

    def validate(self, attrs):
        request = self.context.get("request")
        is_partial = request and request.method == "PATCH"

        if is_partial:
            # PATCH: if images key is provided, it must be non-empty
            if "images" in attrs and not attrs["images"]:
                raise serializers.ValidationError(
                    {"images": "A post must have at least one image."}
                )
        else:
            # POST / PUT: images is required and must be non-empty
            if not attrs.get("images"):
                raise serializers.ValidationError(
                    {"images": "A post must have at least one image."}
                )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        images = validated_data.pop("images")
        user = self.context["request"].user
        user_profile = UserProfile.objects.select_for_update().filter(pk=user.pk).first()
        if user_profile is None:
            raise serializers.ValidationError(
                {"user": "A profile is required to create a post."}
            )
        if user_profile.posts.count() >= Post.MAX_PER_USER:
            raise serializers.ValidationError(
                {"non_field_errors": [f"You can have at most {Post.MAX_PER_USER} posts."]}
            )
        post = Post.objects.create(user=user_profile, **validated_data)
        Image.objects.bulk_create([Image(post=post, image=img) for img in images])
        if settings.POST_MODERATOR_PHONE_NUMBER:
            transaction.on_commit(lambda: send_post_review_sms.delay(post.pk), robust=True)
        return post

    def update(self, instance, validated_data):
        images = validated_data.pop("images", None)
        caption = validated_data.get("caption", instance.caption)
        if caption != instance.caption or images is not None:
            instance.caption = caption
            instance.is_approved = False
            instance.save(update_fields=["caption", "is_approved", "updated_at"])

        if images:
            instance.images.all().delete()
            Image.objects.bulk_create(
                [Image(post=instance, image=img) for img in images]
            )
        return instance

    def to_representation(self, instance):
        return PostReadSerializer(instance, context=self.context).data

    def to_internal_value(self, data):
        # Convert empty string to empty list for ListField
        if hasattr(data, "setlist") and data.get("images") == "":
            data = data.copy()
            data.setlist("images", [])
        return super().to_internal_value(data)

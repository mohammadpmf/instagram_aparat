from django.apps import AppConfig


class InstagramConfig(AppConfig):
    name = "instagram"

    def ready(self):
        from django.contrib.auth import get_user_model
        from django.db.models.signals import m2m_changed, post_delete, post_save

        from .cache import invalidate_public_cache
        from .models import Comment, Image, Post, UserProfile

        for model in (get_user_model(), UserProfile, Post, Image, Comment):
            post_save.connect(invalidate_public_cache, sender=model)
            post_delete.connect(invalidate_public_cache, sender=model)

        def invalidate_likes(sender, action, using, **kwargs):
            if action in ("post_add", "post_remove", "post_clear"):
                invalidate_public_cache(sender, using)

        m2m_changed.connect(invalidate_likes, sender=Post.likes.through, weak=False)

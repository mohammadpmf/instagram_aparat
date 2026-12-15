from rest_framework import permissions


class IsOwnerOrReadOnly(permissions.BasePermission):

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return request.user and request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        return obj.user == getattr(request.user, "profile", None)


class IsProfileOwner(IsOwnerOrReadOnly):
    def has_object_permission(self, request, view, obj):
        return obj.user_id == request.user.pk

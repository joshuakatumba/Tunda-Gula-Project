from rest_framework import permissions


def is_platform_admin(user):
    """The platform owners' account: role admin, Django staff or superuser."""
    return bool(
        user
        and getattr(user, "is_authenticated", False)
        and (user.is_staff or user.is_superuser or getattr(user, "role", None) == "admin")
    )


class IsPlatformAdmin(permissions.BasePermission):
    """Allow access to Django staff/superusers or users with role='admin'."""

    def has_permission(self, request, view):
        return is_platform_admin(request.user)

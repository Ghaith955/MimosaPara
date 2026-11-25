"""Deux rôles : l'admin (superutilisateur Django) et la vendeuse (tout autre compte actif)."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

ADMIN = "admin"
VENDEUSE = "vendeuse"
ROLES = {ADMIN: "Administrateur", VENDEUSE: "Vendeuse"}
ADMIN_ONLY = "Action réservée à l'administrateur."


def role_of(user):
    if not (user and user.is_authenticated and user.is_active):
        return None
    return ADMIN if user.is_superuser else VENDEUSE


def is_admin(user):
    return role_of(user) == ADMIN


class IsAdmin(BasePermission):
    message = ADMIN_ONLY

    def has_permission(self, request, view):
        return is_admin(request.user)


class AdminOrReadOnly(BasePermission):
    """Lecture pour tous les comptes connectés, écriture pour l'admin."""

    message = ADMIN_ONLY

    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or is_admin(request.user)

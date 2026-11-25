"""Connexion par session. Deux rôles : admin et vendeuse (voir permissions.py)."""
from django.contrib.auth import authenticate, login, logout
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from .permissions import ROLES, role_of


class LoginThrottle(AnonRateThrottle):
    rate = "10/min"


def _user(u):
    role = role_of(u)
    return {"id": u.id, "username": u.username, "name": u.get_full_name() or u.username,
            "is_staff": u.is_staff, "role": role, "role_label": ROLES.get(role, "")}


@api_view(["GET"])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def me(request):
    if request.user.is_authenticated:
        return Response(_user(request.user))
    return Response({"detail": "Non connecté."}, status=status.HTTP_401_UNAUTHORIZED)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def login_view(request):
    user = authenticate(
        request,
        username=request.data.get("username", "").strip(),
        password=request.data.get("password", ""),
    )
    if user is None:
        return Response(
            {"detail": "Identifiant ou mot de passe incorrect."}, status=status.HTTP_400_BAD_REQUEST
        )
    login(request, user)
    return Response(_user(user))


@api_view(["POST"])
def logout_view(request):
    logout(request)
    return Response(status=status.HTTP_204_NO_CONTENT)


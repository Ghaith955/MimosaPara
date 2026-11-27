"""Connexion par session. Deux rôles : admin et vendeuse (voir permissions.py)."""
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle

from .audit import record
from .models import AuditLog, UserProfile
from .permissions import ROLES, role_of


class LoginThrottle(AnonRateThrottle):
    rate = "10/min"


def _user(u):
    role = role_of(u)
    return {"id": u.id, "username": u.username, "name": u.get_full_name() or u.username,
            "is_staff": u.is_staff, "role": role, "role_label": ROLES.get(role, ""),
            "must_change_password": UserProfile.of(u).must_change_password}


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



class PasswordThrottle(UserRateThrottle):
    rate = "10/min"


@api_view(["POST"])
@throttle_classes([PasswordThrottle])
def change_password(request):
    """Chaque utilisateur change son propre mot de passe (ancien mot de passe obligatoire)."""
    user = request.user
    old = request.data.get("old_password", "")
    new = request.data.get("new_password", "")
    if not user.check_password(old):
        return Response({"old_password": ["Mot de passe actuel incorrect."]}, status=status.HTTP_400_BAD_REQUEST)
    if old == new:
        return Response({"new_password": ["Choisissez un mot de passe différent de l'actuel."]},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        validate_password(new, user)
    except DjangoValidationError as exc:
        return Response({"new_password": list(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
    user.set_password(new)
    user.save(update_fields=["password"])
    profile = UserProfile.of(user)
    profile.must_change_password = False
    profile.save(update_fields=["must_change_password"])
    update_session_auth_hash(request, user)  # reste connecté après le changement
    record(user, AuditLog.USER_CHANGED, user, {"password": "changé par l'utilisateur"}, label=user.username)
    return Response(_user(user))

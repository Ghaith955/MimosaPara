"""Tant qu'un compte doit changer son mot de passe, l'API lui refuse tout sauf /api/auth/
(qui je suis, connexion, déconnexion, changement de mot de passe)."""
from django.http import JsonResponse

from .models import UserProfile


class PasswordChangeRequired:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        path = request.path
        if (user is not None and user.is_authenticated and path.startswith("/api/")
                and not path.startswith("/api/auth/")
                and UserProfile.objects.filter(user=user, must_change_password=True).exists()):
            return JsonResponse({"detail": "Changez d'abord votre mot de passe."}, status=403)
        return self.get_response(request)

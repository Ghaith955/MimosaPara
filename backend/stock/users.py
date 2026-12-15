"""Gestion des comptes (admin seulement) : créer, modifier, désactiver, choisir le rôle.

Le rôle est porté par `is_superuser` : admin = superutilisateur (+ accès /admin),
vendeuse = compte actif ordinaire. Pas de suppression : on désactive, l'historique garde le nom.
"""
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import mixins, serializers, viewsets
from rest_framework.permissions import IsAuthenticated

from .audit import diff, record
from .models import AuditLog, UserProfile
from .permissions import ADMIN, ROLES, VENDEUSE, IsAdmin

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    # En écriture seulement : la valeur lue est calculée dans to_representation (User n'a pas de champ « role »).
    role = serializers.ChoiceField(choices=list(ROLES.items()), write_only=True,
                                   error_messages={"invalid_choice": "Rôle inconnu."})
    role_label = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False,
                                     style={"input_type": "password"})
    # Code court tapé sur les réceptions (« Code opérateur ») ; unique, sans tenir compte des majuscules.
    operator_code = serializers.RegexField(
        r"^[A-Za-z0-9]{0,10}$", required=False, allow_blank=True, source="profile.operator_code",
        error_messages={"invalid": "Lettres et chiffres seulement, 10 au plus."})

    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "full_name", "role", "role_label",
                  "is_active", "last_login", "date_joined", "password", "operator_code"]
        read_only_fields = ["last_login", "date_joined"]

    def get_role_label(self, obj):
        return ROLES[ADMIN if obj.is_superuser else VENDEUSE]

    def get_full_name(self, obj):
        return obj.get_full_name() or obj.username

    def to_representation(self, obj):
        data = super().to_representation(obj)
        data["role"] = ADMIN if obj.is_superuser else VENDEUSE
        profile = UserProfile.objects.filter(user=obj).first()
        data["operator_code"] = profile.operator_code if profile else ""
        return data

    def validate_operator_code(self, code):
        code = code.strip().upper()
        if code:
            taken = UserProfile.objects.filter(operator_code__iexact=code)
            if self.instance is not None:
                taken = taken.exclude(user=self.instance)
            if taken.exists():
                raise serializers.ValidationError(f"Le code {code} est déjà pris par un autre compte.")
        return code

    @staticmethod
    def _save_code(user, validated):
        code = validated.pop("profile", {}).get("operator_code")
        if code is not None:
            UserProfile.objects.update_or_create(user=user, defaults={"operator_code": code})

    def validate(self, attrs):
        password = attrs.get("password")
        if self.instance is None and not password:
            raise serializers.ValidationError({"password": "Choisissez un mot de passe."})
        if password:
            candidate = self.instance or User(username=attrs.get("username", ""),
                                              first_name=attrs.get("first_name", ""), last_name=attrs.get("last_name", ""))
            try:
                validate_password(password, candidate)
            except Exception as exc:  # ValidationError de Django → message lisible
                raise serializers.ValidationError({"password": list(getattr(exc, "messages", [str(exc)]))})
        if self.instance is not None:
            self._guard_last_admin(attrs)
        return attrs

    def _guard_last_admin(self, attrs):
        """On ne peut ni se retirer ses propres droits, ni laisser l'application sans admin actif."""
        user = self.instance
        losing_admin = user.is_superuser and (attrs.get("role", ADMIN) != ADMIN or attrs.get("is_active", True) is False)
        if not losing_admin:
            return
        if user == self.context["request"].user:
            raise serializers.ValidationError({"role": "Vous ne pouvez pas retirer vos propres droits d'administrateur ni désactiver votre compte."})
        if not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=user.pk).exists():
            raise serializers.ValidationError({"role": "Il doit rester au moins un administrateur actif."})

    @staticmethod
    def _snapshot(user):
        return {"role": ADMIN if user.is_superuser else VENDEUSE, "is_active": user.is_active,
                "first_name": user.first_name, "last_name": user.last_name}

    @staticmethod
    def _apply_role(user, role):
        user.is_superuser = user.is_staff = role == ADMIN

    @transaction.atomic
    def create(self, validated):
        role = validated.pop("role")
        password = validated.pop("password")
        code = validated.pop("profile", {}).get("operator_code", "")
        user = User(**validated)
        self._apply_role(user, role)
        user.set_password(password)
        user.save()
        UserProfile.objects.update_or_create(user=user, defaults={"must_change_password": True, "operator_code": code})
        record(self.context["request"].user, AuditLog.USER_CREATED, user,
               {"role": [None, role], "is_active": [None, user.is_active]}, label=user.username)
        return user

    @transaction.atomic
    def update(self, user, validated):
        before = self._snapshot(user)
        password = validated.pop("password", None)
        self._save_code(user, validated)
        if "role" in validated:
            self._apply_role(user, validated.pop("role"))
        for key, value in validated.items():
            setattr(user, key, value)
        if password:
            user.set_password(password)
        user.save()
        request = self.context["request"]
        changes = diff(before, self._snapshot(user), ["role", "is_active", "first_name", "last_name"])
        if password:
            changes["password"] = "réinitialisé"
            # Mot de passe choisi par l'admin pour quelqu'un d'autre : à changer à la prochaine connexion
            if user != request.user:
                UserProfile.objects.update_or_create(user=user, defaults={"must_change_password": True})
        if changes:
            record(request.user, AuditLog.USER_CHANGED, user, changes, label=user.username)
        if password and user == request.user:
            update_session_auth_hash(request, user)  # l'admin reste connecté après avoir changé son mot de passe
        return user


class UserViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                  mixins.UpdateModelMixin, viewsets.GenericViewSet):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, IsAdmin]
    queryset = User.objects.order_by("-is_active", "-is_superuser", "username")

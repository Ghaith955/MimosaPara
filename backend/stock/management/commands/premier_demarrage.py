"""Préparation d'une base neuve chez le client (appelé par le lanceur à chaque démarrage, sans risque).

    python manage.py premier_demarrage

- applique les mises à jour de la base (migrate) ;
- crée les catégories et paramètres de départ (seed --base) ;
- s'il n'existe aucun administrateur actif : crée le compte « admin » avec le mot de passe
  de départ ADMIN_PASSWORD_DEPART, qui devra être changé à la première connexion.
"""
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand

from stock.models import UserProfile

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD_DEPART = "Mimosa-2026"


class Command(BaseCommand):
    help = "Prépare la base au démarrage : mises à jour, données de référence, compte admin de départ."

    def handle(self, *args, **options):
        call_command("migrate", interactive=False, verbosity=0)
        call_command("seed", base=True, verbosity=0, stdout=self.stdout)
        User = get_user_model()
        if not User.objects.filter(is_superuser=True, is_active=True).exists():
            user = User.objects.create_superuser(ADMIN_USERNAME, "", ADMIN_PASSWORD_DEPART, first_name="Administrateur")
            UserProfile.objects.update_or_create(user=user, defaults={"must_change_password": True})
            self.stdout.write(f"Compte « {ADMIN_USERNAME} » créé (mot de passe de départ à changer).")

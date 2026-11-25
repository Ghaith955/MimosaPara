"""Sauvegarde complète : données + photos dans un seul fichier .zip.

    python manage.py backup              # crée backups/parastock-AAAAMMJJ-HHMMSS.zip
    python manage.py backup --keep 30    # garde les 30 plus récentes

Fonctionne avec SQLite comme avec PostgreSQL (export Django au format JSON).
À planifier chaque soir (Planificateur de tâches Windows ou cron).

Avant une mise à jour (migrations pas encore appliquées), l'export JSON est impossible : le code
attend déjà les nouvelles tables. Avec SQLite, la sauvegarde contient alors une copie exacte du
fichier de base (`db.sqlite3` dans le .zip, à remettre à la place de l'ancien pour revenir en arrière).
"""
import io
import os
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

EXCLUDE = ["contenttypes", "auth.permission", "sessions", "admin.logentry"]


class Command(BaseCommand):
    help = "Sauvegarde la base de données et les photos dans un fichier .zip."

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=settings.BACKUP_KEEP,
                            help="Nombre de sauvegardes à conserver (défaut : %(default)s).")
        parser.add_argument("--dir", default=str(settings.BACKUP_DIR), help="Dossier de destination.")

    def handle(self, *args, keep, dir, **kwargs):
        target = Path(dir)
        target.mkdir(parents=True, exist_ok=True)
        stamp = timezone.localtime().strftime("%Y%m%d-%H%M%S")
        path = target / f"parastock-{stamp}.zip"

        connection = connections[DEFAULT_DB_ALIAS]
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
        raw_copy = None
        if pending:
            if connection.vendor != "sqlite":
                raise CommandError(
                    f"{len(pending)} migration(s) pas encore appliquée(s) : l'export JSON est impossible. "
                    "Sauvegardez la base avec pg_dump avant de lancer migrate."
                )
            raw_copy = self._sqlite_copy(connection.settings_dict["NAME"])
        else:
            data = io.StringIO()
            call_command("dumpdata", exclude=EXCLUDE, natural_foreign=True, indent=1, stdout=data)

        media_root = Path(settings.MEDIA_ROOT)
        photos = 0
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            if raw_copy:
                zf.write(raw_copy, "db.sqlite3")
                Path(raw_copy).unlink()
            else:
                zf.writestr("data.json", data.getvalue())
            if media_root.exists():
                for f in media_root.rglob("*"):
                    if f.is_file():
                        zf.write(f, f"media/{f.relative_to(media_root).as_posix()}")
                        photos += 1

        old = sorted(target.glob("parastock-*.zip"), reverse=True)[keep:]
        for f in old:
            f.unlink()

        if raw_copy:
            self.stdout.write(self.style.WARNING(
                f"{len(pending)} migration(s) en attente : copie exacte du fichier SQLite (db.sqlite3) au lieu de l'export JSON."
            ))
        size = path.stat().st_size / 1024
        self.stdout.write(self.style.SUCCESS(
            f"Sauvegarde créée : {path} ({size:.0f} Ko, {photos} photo(s)). "
            f"{len(old)} ancienne(s) supprimée(s)."
        ))

    @staticmethod
    def _sqlite_copy(db_path):
        """Copie cohérente même si l'application tourne (API de sauvegarde de SQLite)."""
        fd, name = tempfile.mkstemp(suffix=".sqlite3")
        os.close(fd)  # Windows : un fichier encore ouvert ne peut pas être supprimé
        tmp = Path(name)
        src, dst = sqlite3.connect(db_path), sqlite3.connect(tmp)
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        return tmp

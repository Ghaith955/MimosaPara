"""Sauvegarde complète : données + photos dans un seul fichier .zip.

    python manage.py backup              # crée backups/parastock-AAAAMMJJ-HHMMSS.zip
    python manage.py backup --keep 30    # garde les 30 plus récentes

Fonctionne avec SQLite comme avec PostgreSQL (export Django au format JSON).
À planifier chaque soir (Planificateur de tâches Windows ou cron).
"""
import io
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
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

        data = io.StringIO()
        call_command("dumpdata", exclude=EXCLUDE, natural_foreign=True, indent=1, stdout=data)

        media_root = Path(settings.MEDIA_ROOT)
        photos = 0
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("data.json", data.getvalue())
            if media_root.exists():
                for f in media_root.rglob("*"):
                    if f.is_file():
                        zf.write(f, f"media/{f.relative_to(media_root).as_posix()}")
                        photos += 1

        old = sorted(target.glob("parastock-*.zip"), reverse=True)[keep:]
        for f in old:
            f.unlink()

        size = path.stat().st_size / 1024
        self.stdout.write(self.style.SUCCESS(
            f"Sauvegarde créée : {path} ({size:.0f} Ko, {photos} photo(s)). "
            f"{len(old)} ancienne(s) supprimée(s)."
        ))

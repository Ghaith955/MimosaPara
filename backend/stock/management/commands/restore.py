"""Restaure une sauvegarde créée par `python manage.py backup`.

    python manage.py restore backups/parastock-20261117-210000.zip --yes

ATTENTION : remplace toutes les données actuelles (produits, lots, mouvements,
fournisseurs, compte) et les photos par celles de la sauvegarde.
"""
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Restaure les données et les photos depuis une sauvegarde .zip (remplace tout)."

    def add_arguments(self, parser):
        parser.add_argument("archive", help="Chemin du fichier .zip de sauvegarde.")
        parser.add_argument("--yes", action="store_true", help="Confirme le remplacement des données actuelles.")

    def handle(self, *args, archive, yes, **kwargs):
        path = Path(archive)
        if not path.is_file():
            raise CommandError(f"Fichier introuvable : {path}")
        if not yes:
            raise CommandError("Cette opération remplace toutes les données actuelles. Relancez avec --yes pour confirmer.")

        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if "data.json" not in names:
                raise CommandError("Ce fichier n'est pas une sauvegarde Mimosa Para (data.json absent).")

            with tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                zf.extract("data.json", tmp)
                with transaction.atomic():
                    call_command("flush", interactive=False, verbosity=0)
                    call_command("loaddata", str(tmp / "data.json"), verbosity=0)

                media_root = Path(settings.MEDIA_ROOT)
                staged = tmp / "media"
                for name in names:
                    p = PurePosixPath(name)
                    # Refuse tout chemin qui sortirait du dossier media
                    if p.parts[:1] != ("media",) or ".." in p.parts or p.is_absolute() or name.endswith("/"):
                        continue
                    dest = staged.joinpath(*p.parts[1:])
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(name) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out)

                if media_root.exists():
                    shutil.rmtree(media_root)
                if staged.exists():
                    shutil.copytree(staged, media_root)
                else:
                    media_root.mkdir(parents=True, exist_ok=True)

        self.stdout.write(self.style.SUCCESS(f"Sauvegarde restaurée depuis {path}."))

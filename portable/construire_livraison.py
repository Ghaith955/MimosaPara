"""Fabrique le dossier de livraison portable : release\\Mimosa Para\\ (+ un .zip du même dossier).

À lancer sur le PC de développement (Internet nécessaire une seule fois pour Python embarqué et les wheels) :
    backend\\.venv\\Scripts\\python portable\\construire_livraison.py

Le dossier produit ne contient ni base de données, ni photos, ni .env, ni outils de développement.
Chez le client : rien à installer, rien à télécharger.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORTABLE = ROOT / "portable"
RELEASE = ROOT / "release"
CACHE = RELEASE / "cache"
OUT = RELEASE / "Mimosa Para"
APP = OUT / "app"
PY_DIR = APP / "python"

PYTHON_VERSION = "3.13.17"
PYTHON_TAG = "313"
PYTHON_ZIP = f"python-{PYTHON_VERSION}-embed-amd64.zip"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/{PYTHON_ZIP}"
VERSION = __import__("datetime").datetime.now().strftime("%Y.%m.%d-%Hh%M")  # ex. 2026.11.26-17h40
NOT_AT_RUNTIME ={"gunicorn", "psycopg", "psycopg-binary"}  # Linux / PostgreSQL : inutiles sur le PC du client


def step(text):
    print(f"\n==> {text}", flush=True)


def run(cmd, **kw):
    print("   $ " + " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def main():
    step("Compilation de l'interface")
    run(["npm.cmd", "--prefix", ROOT / "frontend", "run", "build"])

    step(f"Python embarqué officiel {PYTHON_VERSION} (python.org)")
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = CACHE / PYTHON_ZIP
    if not archive.exists():
        urllib.request.urlretrieve(PYTHON_URL, archive)
    print(f"   SHA-256 {hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}")
    if OUT.exists():
        shutil.rmtree(OUT)
    PY_DIR.mkdir(parents=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(PY_DIR)
    # Chemins de recherche : relatifs au dossier python\, donc valables sur n'importe quel lecteur.
    (PY_DIR / f"python{PYTHON_TAG}._pth").write_text(
        f"python{PYTHON_TAG}.zip\n.\nLib\\site-packages\n..\\backend\n", encoding="utf-8")
    sig = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"(Get-AuthenticodeSignature '{PY_DIR / 'python.exe'}').SignerCertificate.Subject"],
        capture_output=True, text=True).stdout.strip()
    print(f"   Signature de python.exe : {sig}")
    if "Python Software Foundation" not in sig:
        sys.exit("python.exe n'est pas signé par la Python Software Foundation : arrêt.")

    step("Dépendances (wheels Windows 64 bits pour Python 3.13)")
    reqs = [line.strip() for line in (ROOT / "backend" / "requirements.txt").read_text().splitlines()
            if line.strip() and line.split("==")[0].lower() not in NOT_AT_RUNTIME]
    run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--quiet", "--no-compile",
         "--target", PY_DIR / "Lib" / "site-packages", "--platform", "win_amd64",
         "--python-version", PYTHON_VERSION.rsplit(".", 1)[0], "--implementation", "cp",
         "--only-binary=:all:", *reqs])

    step("Code de l'application (sans tests, caches ni fichiers locaux)")
    shutil.copytree(
        ROOT / "backend", APP / "backend",
        ignore=shutil.ignore_patterns(".venv", "__pycache__", "*.pyc", "media", "backups", "staticfiles",
                                      ".env", ".env.*", "*.sqlite3", "tests.py", "entrypoint.sh", "*.log",
                                      "requirements.txt"))
    shutil.copytree(ROOT / "frontend" / "dist", APP / "interface", ignore=shutil.ignore_patterns("*.map"))
    shutil.copy2(PORTABLE / "lanceur.py", APP / "lanceur.py")
    shutil.copy2(PORTABLE / "mimosa.ico", APP / "mimosa.ico")
    (APP / "VERSION").write_text(VERSION, encoding="utf-8")

    step("Fichiers statiques de l'administration (collectstatic)")
    env = {"DJANGO_DEBUG": "False", "DJANGO_SECRET_KEY": "construction", "DJANGO_SETTINGS_MODULE": "config.settings",
           "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows")}
    run([PY_DIR / "python.exe", APP / "backend" / "manage.py", "collectstatic", "--noinput", "-v", "0"],
        cwd=APP / "backend", env=env)
    for source_map in APP.rglob("*.map"):  # cartes de sources des paquets tiers (Django REST framework)
        source_map.unlink()

    step("Précompilation (démarrage plus rapide, surtout depuis une clé USB)")
    run([PY_DIR / "python.exe", "-m", "compileall", "-q", "-j", "0", PY_DIR / "Lib" / "site-packages",
         APP / "backend", APP / "lanceur.py"], env=env)

    step("Lanceurs, LISEZMOI, guides, dossiers de données")
    for name, text in LAUNCHERS.items():
        (OUT / name).write_bytes(text.replace("\n", "\r\n").encode("ascii"))
    shutil.copy2(PORTABLE / "LISEZMOI.txt", OUT / "LISEZMOI.txt")
    guides = ROOT / "docs" / "guides"
    if guides.exists():
        shutil.copytree(guides, OUT / "Guides", ignore=shutil.ignore_patterns("captures-brutes", "*.py", "*.js"))
    (OUT / "donnees").mkdir()
    (OUT / "sauvegardes").mkdir()

    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    count = sum(1 for f in OUT.rglob("*") if f.is_file())
    step(f"Dossier prêt : {OUT}  ({count} fichiers, {size / 1024 / 1024:.0f} Mo)")
    zip_path = RELEASE / "Mimosa Para.zip"
    zip_path.unlink(missing_ok=True)
    shutil.make_archive(str(zip_path.with_suffix("")), "zip", RELEASE, "Mimosa Para")
    print(f"   Archive : {zip_path} ({zip_path.stat().st_size / 1024 / 1024:.0f} Mo)")

    # Paquet de mise à jour pour un PC déjà installé : le programme seulement, jamais donnees\ ni sauvegardes\.
    # Sans le moteur Python (inchangé d'habitude) sauf avec --avec-python.
    with_python = "--avec-python" in sys.argv
    for old in RELEASE.glob("Mise a jour Mimosa Para*.zip"):
        old.unlink()
    update_zip = RELEASE / f"Mise a jour Mimosa Para {VERSION}{' (avec moteur)' if with_python else ''}.zip"
    skipped = ("donnees/", "sauvegardes/") + (() if with_python else ("app/python/",))
    with zipfile.ZipFile(update_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(OUT.rglob("*")):
            rel = f.relative_to(OUT).as_posix()
            if f.is_file() and not rel.startswith(skipped):
                zf.write(f, f"Mimosa Para/{rel}")
    print(f"   Mise à jour : {update_zip} ({update_zip.stat().st_size / 1024 / 1024:.1f} Mo)")


LAUNCHERS = {
    "Lancer l'application.cmd": r'''@echo off
rem Mimosa Para : demarre le serveur (sans fenetre noire) puis ouvre l'application.
rem Arret : "Arreter l'application" (ou arret du PC).
cd /d "%~dp0"
if not exist "app\python\pythonw.exe" (
  echo Fichier manquant : app\python\pythonw.exe
  echo Recopiez le dossier Mimosa Para complet.
  pause
  exit /b 1
)
start "" "app\python\pythonw.exe" "app\lanceur.py"
''',
    "Arrêter l'application.cmd": r'''@echo off
rem Mimosa Para : arret propre du serveur.
cd /d "%~dp0"
start "" "app\python\pythonw.exe" "app\lanceur.py" --arreter
''',
    "Sauvegarder.cmd": r'''@echo off
rem Mimosa Para : copie datee de la base et des photos dans le dossier "sauvegardes".
cd /d "%~dp0"
start "" "app\python\pythonw.exe" "app\lanceur.py" --sauvegarder
''',
    "Restaurer une sauvegarde.cmd": r'''@echo off
rem Mimosa Para : remet une sauvegarde en place (les donnees actuelles sont copiees avant).
cd /d "%~dp0"
title Mimosa Para - restauration
"app\python\python.exe" "app\lanceur.py" --restaurer
''',
    "Mettre à jour.cmd": r'''@echo off
rem Mimosa Para : installe un paquet "Mise a jour Mimosa Para....zip" (glisse sur ce fichier, ou trouve
rem dans ce dossier / Telechargements / Bureau). Les donnees et sauvegardes ne sont jamais touchees.
cd /d "%~dp0"
title Mimosa Para - mise a jour
"app\python\python.exe" "app\lanceur.py" --mettre-a-jour %1
''',
}

if __name__ == "__main__":
    main()

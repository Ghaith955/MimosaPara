"""Mimosa Para — lanceur portable. Aucune installation : tout est dans le dossier livré.

    python lanceur.py              démarre (ou rouvre) l'application
    python lanceur.py --arreter    arrête proprement le serveur
    python lanceur.py --sauvegarder
    python lanceur.py --restaurer
    python lanceur.py --mettre-a-jour [paquet.zip]

Arborescence (chemins calculés depuis ce fichier, donc valables sur n'importe quel lecteur) :
    <dossier>\\app\\lanceur.py, app\\python\\ (Python embarqué), app\\backend\\, app\\interface\\
    <dossier>\\donnees\\     base mimosa.sqlite3, photos\\, clé secrète, journal
    <dossier>\\sauvegardes\\ copies datées (.zip)
"""
import ctypes
import datetime
import json
import os
import secrets
import socket
import sqlite3
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

APP = Path(__file__).resolve().parent
ROOT = APP.parent
DATA = ROOT / "donnees"
PHOTOS = DATA / "photos"
DB = DATA / "mimosa.sqlite3"
BACKUPS = ROOT / "sauvegardes"
STATE = DATA / "serveur.json"      # port du serveur en marche
PORT_FILE = DATA / "port.txt"      # dernier port utilisé : repris au redémarrage (la fenêtre ouverte se reconnecte)
STOP_FLAG = DATA / "arreter.demande"
LOG = DATA / "journal.txt"
VERSION_FILE = APP / "VERSION"           # version du programme (écrite à la construction)
LAST_VERSION = DATA / "version.txt"      # dernière version qui a ouvert ces données
UPDATE_PREFIX = "Mimosa Para/"           # racine des fichiers dans un paquet de mise à jour
UPDATE_PATTERN = "Mise a jour Mimosa Para*.zip"
TITLE = "Mimosa Para"
PORTS = range(8000, 8100)
AUTO_BACKUPS_KEPT = 30


# ---------- messages ----------

CONSOLE = sys.stdout is not None  # False sous pythonw : le serveur tourne sans fenêtre noire


def log(text):
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        # BOM au premier écriture : le Bloc-notes et PowerShell affichent bien les accents.
        with open(LOG, "a", encoding="utf-8" if LOG.exists() else "utf-8-sig") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")
    except OSError:
        pass
    if CONSOLE:
        try:
            print(text, flush=True)
        except Exception:
            pass


def message(text, error=True):
    """Fenêtre Windows au premier plan (le terminal peut être réduit)."""
    flags = (0x10 if error else 0x40) | 0x10000 | 0x40000  # icône + premier plan + au-dessus
    ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags)


def ask(text):
    flags = 0x4 | 0x20 | 0x10000 | 0x40000  # Oui/Non + question + premier plan
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags) == 6


def fail(text, detail=None):
    log("ERREUR : " + text + (f"\n{detail}" if detail else ""))
    message(text + "\n\nDétail enregistré dans : donnees\\journal.txt")
    sys.exit(1)


# ---------- serveur déjà lancé ? ----------

def responds(port):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/api/auth/me/", timeout=2)
        return True
    except urllib.error.HTTPError:
        return True  # 401 : le serveur répond
    except Exception:
        return False


def running_port():
    try:
        port = json.loads(STATE.read_text(encoding="utf-8"))["port"]
    except Exception:
        return None
    return port if responds(port) else None


def free_port():
    try:
        last = int(PORT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = None
    for port in ([last] if last in PORTS else []) + list(PORTS):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return None


# ---------- Django ----------

def secret_key():
    path = DATA / "cle-secrete.txt"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(50), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def setup_django(port):
    os.environ.update({
        "DJANGO_SETTINGS_MODULE": "config.settings",
        "DJANGO_DEBUG": "False",
        "DJANGO_SECRET_KEY": secret_key(),
        "DJANGO_SQLITE_PATH": str(DB),
        "DJANGO_MEDIA_ROOT": str(PHOTOS),
        "BACKUP_DIR": str(BACKUPS),
        "FRONTEND_DIST": str(APP / "interface"),
        "DJANGO_ALLOWED_HOSTS": "localhost,127.0.0.1",
        "DJANGO_TRUSTED_ORIGINS": f"http://localhost:{port},http://127.0.0.1:{port}",
        "DJANGO_SERVE_MEDIA": "True",
        "DJANGO_LOG_LEVEL": "ERROR",
    })
    os.environ.pop("DATABASE_URL", None)
    sys.path.insert(0, str(APP / "backend"))
    import django
    django.setup()


# ---------- sauvegardes ----------

def make_backup(auto=False, label=""):
    """Copie cohérente de la base (même si l'application tourne) + photos, dans un .zip daté."""
    if not DB.exists():
        return None
    BACKUPS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%Hh%M")
    prefix = "auto-" if auto else f"{label}-" if label else ""
    target = BACKUPS / f"sauvegarde-{prefix}{stamp}.zip"
    n = 2
    while target.exists():  # jamais écraser une sauvegarde (ex. celle qu'on est en train de restaurer)
        target = BACKUPS / f"sauvegarde-{prefix}{stamp}-{n}.zip"
        n += 1
    tmp = DATA / "copie-en-cours.sqlite3"
    src = sqlite3.connect(DB)
    dst = sqlite3.connect(tmp)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(tmp, "mimosa.sqlite3")
        if PHOTOS.exists():
            for f in PHOTOS.rglob("*"):
                if f.is_file():
                    zf.write(f, f"photos/{f.relative_to(PHOTOS).as_posix()}")
    tmp.unlink()
    if auto:
        for old in sorted(BACKUPS.glob("sauvegarde-auto-*.zip"))[:-AUTO_BACKUPS_KEPT]:
            old.unlink()
    return target


def daily_backup():
    today = datetime.date.today().strftime("%Y-%m-%d")
    if DB.exists() and not any(BACKUPS.glob(f"sauvegarde-*{today}_*.zip")):
        path = make_backup(auto=True)
        log(f"Sauvegarde automatique du jour : {path.name}")


def current_version():
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return "inconnue"


def backup_if_new_version():
    """Après une mise à jour, sauvegarde AVANT que la base soit adaptée à la nouvelle version."""
    version = current_version()
    last = LAST_VERSION.read_text(encoding="utf-8").strip() if LAST_VERSION.exists() else None
    if last == version:
        return
    if DB.exists():
        path = make_backup(label="avant-mise-a-jour")
        log(f"Nouvelle version {version} (avant : {last or 'inconnue'}). Sauvegarde : {path.name}")
    LAST_VERSION.write_text(version, encoding="utf-8")


# ---------- commandes ----------

def check_folder():
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        BACKUPS.mkdir(parents=True, exist_ok=True)
        probe = DATA / ".ecriture"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        fail("Impossible d'écrire dans le dossier de Mimosa Para (clé verrouillée ou en lecture seule ?).\n"
             "Copiez le dossier sur le PC puis relancez.", repr(exc))
    for needed in (APP / "python" / "python.exe", APP / "backend" / "manage.py", APP / "interface" / "index.html"):
        if not needed.exists():
            fail(f"Fichier manquant : {needed.relative_to(ROOT)}.\nRecopiez le dossier Mimosa Para complet.")


def on_usb_stick():
    drive = str(ROOT)[:3]
    return ctypes.windll.kernel32.GetDriveTypeW(drive) == 2  # DRIVE_REMOVABLE


def open_app(port):
    url = f"http://localhost:{port}/"
    if os.environ.get("MIMOSA_SANS_NAVIGATEUR"):  # tests automatiques : pas de fenêtre
        return
    # Fenêtre dédiée avec impression directe des factures (Edge, présent sur Windows 10 et 11)
    profile = Path(os.environ.get("LOCALAPPDATA", str(DATA))) / "MimosaPara" / "navigateur"
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    browser = next((c for c in candidates if c.exists()), None)
    if browser:
        import subprocess
        subprocess.Popen([str(browser), f"--app={url}", "--kiosk-printing", f"--user-data-dir={profile}",
                          "--no-first-run", "--no-default-browser-check"], close_fds=True)
    else:
        import webbrowser
        webbrowser.open(url)


SHORTCUT_DONE = DATA / "raccourci-bureau.txt"  # dossier pour lequel le raccourci a été créé


def desktop_shortcut():
    """Raccourci « Mimosa Para » sur le Bureau, une fois par emplacement du dossier.

    Pas depuis une clé USB (le raccourci ne marcherait plus clé retirée). Si l'utilisateur le supprime,
    il ne revient pas ; si le dossier est déplacé, il est recréé vers le nouvel emplacement.
    """
    if on_usb_stick():
        return
    try:
        if SHORTCUT_DONE.exists() and SHORTCUT_DONE.read_text(encoding="utf-8").strip() == str(ROOT):
            return
        import subprocess
        # Chemins passés par variables d'environnement : aucun souci d'apostrophe (« Lancer l'application »).
        env = dict(os.environ, MP_TARGET=str(ROOT / "Lancer l'application.cmd"), MP_DIR=str(ROOT),
                   MP_ICON=str(APP / "mimosa.ico"), MP_DESKTOP=os.environ.get("MIMOSA_BUREAU", ""))
        script = (
            "$d = if ($env:MP_DESKTOP) { $env:MP_DESKTOP } else { [Environment]::GetFolderPath('Desktop') };"
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Mimosa Para.lnk'));"
            "$s.TargetPath = $env:MP_TARGET; $s.WorkingDirectory = $env:MP_DIR;"
            "$s.IconLocation = $env:MP_ICON + ',0'; $s.WindowStyle = 7;"
            "$s.Description = 'Démarrer Mimosa Para'; $s.Save()"
        )
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       env=env, check=True, capture_output=True, timeout=30,
                       creationflags=0x08000000)  # CREATE_NO_WINDOW
        SHORTCUT_DONE.write_text(str(ROOT), encoding="utf-8")
        log("Raccourci « Mimosa Para » créé sur le Bureau.")
    except Exception as exc:  # jamais bloquant : l'application marche sans raccourci
        log(f"Raccourci sur le Bureau non créé : {exc!r}")


def start():
    check_folder()
    port = running_port()
    if port:  # déjà en marche : on rouvre seulement la fenêtre
        open_app(port)
        return
    if on_usb_stick() and not ask(
        "Mimosa Para est lancé depuis une clé USB.\n\n"
        "Si la clé est retirée pendant l'utilisation, les dernières données peuvent être perdues. "
        "Conseil : copiez le dossier « Mimosa Para » sur le PC (Bureau ou C:\\) et lancez-le depuis là.\n\n"
        "Continuer quand même depuis la clé ?"
    ):
        return
    port = free_port()
    if port is None:
        fail(f"Aucun port libre entre {PORTS.start} et {PORTS.stop - 1}.\nRedémarrez le PC puis relancez.")

    PORT_FILE.write_text(str(port), encoding="utf-8")
    log("Démarrage de Mimosa Para…")
    try:
        setup_django(port)
        backup_if_new_version()
        daily_backup()
        from django.core.management import call_command
        import io
        call_command("premier_demarrage", verbosity=0, stdout=io.StringIO())
    except sqlite3.OperationalError as exc:
        fail("La base de données est occupée ou illisible.\n"
             "Fermez les autres fenêtres de Mimosa Para, attendez quelques secondes et relancez.", traceback.format_exc())
    except Exception as exc:
        if "locked" in str(exc).lower():
            fail("La base de données est verrouillée par une autre fenêtre de Mimosa Para.\n"
                 "Fermez-la puis relancez.", traceback.format_exc())
        fail("Mimosa Para n'a pas pu démarrer.", traceback.format_exc())

    from waitress import create_server
    from config.wsgi import application
    try:
        server = create_server(application, host="127.0.0.1", port=port, threads=8)
    except OSError:
        fail(f"Le port {port} vient d'être pris par un autre programme.\nRelancez Mimosa Para.", traceback.format_exc())
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(60):
        if responds(port):
            break
        time.sleep(0.25)
    STATE.write_text(json.dumps({"port": port, "pid": os.getpid()}), encoding="utf-8")
    STOP_FLAG.unlink(missing_ok=True)
    open_app(port)
    desktop_shortcut()

    log(f"Mimosa Para est en marche : http://localhost:{port}/")
    if CONSOLE:
        print("\n  Ne fermez pas cette fenêtre pendant l'utilisation.")
        print("  Pour arrêter : « Arrêter l'application », ou fermez cette fenêtre.\n", flush=True)
    try:
        while not STOP_FLAG.exists():
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    server.close()
    STATE.unlink(missing_ok=True)
    STOP_FLAG.unlink(missing_ok=True)
    log("Mimosa Para arrêté.")


def stop(quiet=False):
    port = running_port()
    if not port:
        STATE.unlink(missing_ok=True)
        if not quiet:
            message("Mimosa Para n'était pas en marche.", error=False)
        return True
    STOP_FLAG.write_text("stop", encoding="utf-8")
    for _ in range(40):
        if not responds(port):
            break
        time.sleep(0.25)
    if responds(port):
        if not quiet:
            message("Mimosa Para ne répond pas à l'arrêt.\nFermez la fenêtre « Mimosa Para » dans la barre des tâches.")
        return False
    if not quiet:
        message("Mimosa Para est arrêté. Vous pouvez fermer sa fenêtre de navigateur.", error=False)
    return True


def backup():
    check_folder()
    if not DB.exists():
        message("Il n'y a encore rien à sauvegarder : lancez d'abord Mimosa Para une fois.", error=False)
        return
    path = make_backup()
    log(f"Sauvegarde manuelle : {path.name}")
    message(f"Sauvegarde créée :\n{path}\n\nConseil : copiez aussi le dossier « sauvegardes » sur une clé USB.", error=False)


def restore():
    check_folder()
    files = sorted(BACKUPS.glob("sauvegarde-*.zip"), reverse=True)
    print("\n  RESTAURER UNE SAUVEGARDE DE MIMOSA PARA\n")
    if not files:
        print("  Aucune sauvegarde dans le dossier « sauvegardes ».")
        input("\n  Appuyez sur Entrée pour fermer.")
        return
    for i, f in enumerate(files[:20], 1):
        print(f"   {i:2d}.  {f.stem.replace('sauvegarde-', '').replace('auto-', '(auto) ').replace('avant-mise-a-jour-', '(avant mise à jour) ')}")
    choice = input("\n  Numéro de la sauvegarde à remettre (Entrée = annuler) : ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= min(len(files), 20):
        print("  Annulé, rien n'a changé.")
        input("\n  Appuyez sur Entrée pour fermer.")
        return
    chosen = files[int(choice) - 1]
    print(f"\n  Les données actuelles seront remplacées par : {chosen.name}")
    print("  (une copie des données actuelles est faite avant, par sécurité)")
    if input("  Tapez OUI pour confirmer : ").strip().upper() != "OUI":
        print("  Annulé, rien n'a changé.")
        input("\n  Appuyez sur Entrée pour fermer.")
        return
    if not stop(quiet=True):
        fail("Arrêtez d'abord Mimosa Para (fermez sa fenêtre), puis relancez la restauration.")
    with zipfile.ZipFile(chosen) as zf:
        if "mimosa.sqlite3" not in zf.namelist():
            fail(f"{chosen.name} n'est pas une sauvegarde de Mimosa Para.")
        safety = make_backup()
        if safety:
            print(f"  Copie de sécurité des données actuelles : {safety.name}")
        tmp = DATA / "restauration"
        if tmp.exists():
            import shutil
            shutil.rmtree(tmp)
        for name in zf.namelist():
            # Sécurité : jamais de chemin hors du dossier de restauration
            if name.startswith("/") or ".." in Path(name).parts:
                fail(f"{chosen.name} contient un chemin interdit ({name}).")
        zf.extractall(tmp)
    import shutil
    (tmp / "mimosa.sqlite3").replace(DB)
    if PHOTOS.exists():
        shutil.rmtree(PHOTOS)
    if (tmp / "photos").exists():
        (tmp / "photos").replace(PHOTOS)
    shutil.rmtree(tmp, ignore_errors=True)
    log(f"Restauration de {chosen.name}")
    print(f"\n  Terminé : les données de {chosen.name} sont remises en place.")
    print("  Relancez Mimosa Para avec « Lancer l'application ».")
    input("\n  Appuyez sur Entrée pour fermer.")


def find_update(arg):
    if arg:
        return Path(arg.strip('"'))
    places = [ROOT, ROOT.parent, Path.home() / "Downloads", Path.home() / "Téléchargements", Path.home() / "Desktop"]
    found = [f for d in places if d.is_dir() for f in d.glob(UPDATE_PATTERN)]
    return max(found, key=lambda f: f.stat().st_mtime) if found else None


UPDATED_DIRS = ("app/backend", "app/interface", "Guides")  # remplacés en entier : pas de vieux fichiers qui traînent


def update(arg=None):
    """Remplace le programme (dossiers app et Guides, lanceurs) par celui du paquet. Les données ne sont jamais touchées."""
    import shutil

    def done(text):
        print("\n  " + text)
        input("\n  Appuyez sur Entrée pour fermer.")

    check_folder()
    print("\n  MISE À JOUR DE MIMOSA PARA\n")
    package = find_update(arg)
    if not package or not package.is_file():
        return done("Aucun paquet « Mise a jour Mimosa Para….zip » trouvé.\n"
                    "  Glissez le fichier .zip sur « Mettre à jour », ou mettez-le dans le dossier Mimosa Para.")
    try:
        zf = zipfile.ZipFile(package)
    except zipfile.BadZipFile:
        return done(f"{package.name} est abîmé (téléchargement incomplet ?). Téléchargez-le à nouveau.")
    with zf:
        names = zf.namelist()
        if UPDATE_PREFIX + "app/VERSION" not in names:
            return done(f"{package.name} n'est pas une mise à jour de Mimosa Para.")
        for name in names:
            rel = Path(name[len(UPDATE_PREFIX):]) if name.startswith(UPDATE_PREFIX) else None
            if rel is None or ".." in rel.parts or (rel.parts and rel.parts[0] in ("donnees", "sauvegardes")):
                return done(f"{package.name} contient un chemin interdit ({name}) : rien n'a été changé.")
        if any(n.startswith(UPDATE_PREFIX + "app/python/") for n in names):
            return done("Cette mise à jour remplace aussi le moteur Python : elle s'installe à la main.\n"
                        "  Arrêtez Mimosa Para, ouvrez le .zip et glissez son dossier « Mimosa Para »\n"
                        "  sur le dossier actuel, puis choisissez « Remplacer ».")
        new_version = zf.read(UPDATE_PREFIX + "app/VERSION").decode("utf-8").strip()
        print(f"  Version actuelle : {current_version()}")
        print(f"  Nouvelle version : {new_version}   ({package.name})")
        print("  Vos données (dossier donnees) et vos sauvegardes ne sont pas touchées.")
        if input("\n  Tapez OUI pour mettre à jour : ").strip().upper() != "OUI":
            return done("Annulé, rien n'a changé.")
        if not stop(quiet=True):
            fail("Arrêtez d'abord Mimosa Para (fermez sa fenêtre), puis relancez la mise à jour.")
        work = ROOT / "maj-en-cours"
        shutil.rmtree(work, ignore_errors=True)
        zf.extractall(work)
    new_root = work / UPDATE_PREFIX.rstrip("/")
    swapped = []  # (dossier, ancienne version mise de côté) pour revenir en arrière en cas d'échec
    try:
        for rel in UPDATED_DIRS:
            src, dst = new_root / rel, ROOT / rel
            if not src.exists():
                continue
            old = dst.with_name(dst.name + ".ancien")
            shutil.rmtree(old, ignore_errors=True)
            if dst.exists():
                dst.rename(old)
            swapped.append((dst, old))
            src.rename(dst)
        for f in new_root.rglob("*"):  # le reste, fichier par fichier : lanceur.py, VERSION, .cmd, LISEZMOI…
            rel = f.relative_to(new_root)
            if f.is_file() and not any(rel.as_posix().startswith(d + "/") for d in UPDATED_DIRS):
                (ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, ROOT / rel)
    except OSError:
        for dst, old in reversed(swapped):
            shutil.rmtree(dst, ignore_errors=True)
            if old.exists():
                old.rename(dst)
        shutil.rmtree(work, ignore_errors=True)
        fail("La mise à jour n'a pas pu être copiée (fichier ouvert ou antivirus ?).\n"
             "Rien n'a changé. Redémarrez le PC et réessayez.", traceback.format_exc())
    for _, old in swapped:
        shutil.rmtree(old, ignore_errors=True)
    shutil.rmtree(work, ignore_errors=True)
    log(f"Mise à jour installée : {new_version} ({package.name})")
    print(f"\n  Mise à jour {new_version} installée.")
    print("  Mimosa Para redémarre ; une sauvegarde est faite avant d'adapter la base.")
    if not os.environ.get("MIMOSA_SANS_NAVIGATEUR"):
        os.startfile(ROOT / "Lancer l'application.cmd")
    input("\n  Appuyez sur Entrée pour fermer.")


if __name__ == "__main__":
    os.chdir(ROOT)
    if not CONSOLE:  # pythonw : pas de console ; les erreurs du serveur vont dans le journal
        try:
            DATA.mkdir(parents=True, exist_ok=True)
            sys.stdout = sys.stderr = open(LOG, "a", encoding="utf-8" if LOG.exists() else "utf-8-sig", buffering=1)
        except OSError:
            sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if command == "--arreter":
            stop()
        elif command == "--sauvegarder":
            backup()
        elif command == "--restaurer":
            restore()
        elif command == "--mettre-a-jour":
            update(sys.argv[2] if len(sys.argv) > 2 else None)
        else:
            start()
    except SystemExit:
        raise
    except Exception:
        fail("Erreur inattendue dans Mimosa Para.", traceback.format_exc())

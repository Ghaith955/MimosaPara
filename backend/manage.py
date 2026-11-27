#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    if sys.stdout is None or sys.stderr is None:
        # Lancé sans console (pythonw, sauvegarde planifiée de Windows) : les messages vont
        # dans backups/journal.log au lieu de faire échouer la commande.
        log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backups')
        os.makedirs(log_dir, exist_ok=True)
        log = open(os.path.join(log_dir, 'journal.log'), 'a', encoding='utf-8')
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()

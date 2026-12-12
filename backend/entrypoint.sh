#!/bin/sh
# Démarrage du conteneur : base à jour, puis serveur.
set -e
python manage.py migrate --noinput
python manage.py seed || true
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 2 --timeout 60

# Mimosa Para — gestion de stock pour parapharmacie

Django REST API (`backend/`) + React/Vite (`frontend/`).

## Démarrer

```bash
# 1. API Django (port 8000)
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env                       # puis mettre DJANGO_DEBUG=True pour le développement
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py seed          # crée le compte + données de démonstration (--reset pour recommencer)
.venv\Scripts\python manage.py runserver

# 2. Interface React (port 5173) — dans un autre terminal
cd frontend
npm install
npm run dev
```

Ouvrir http://localhost:5173. Vite redirige `/api` vers Django.

## Compte

L'application a **un seul utilisateur** : `pharmacien`. `seed` le crée avec le mot de passe de la variable
`PARASTOCK_DEV_PASSWORD`, ou à défaut un mot de passe tiré au sort qu'il affiche une seule fois.
Changez-le avant de livrer :

```bash
.venv\Scripts\python manage.py changepassword pharmacien
```

Toute l'API exige d'être connecté (session Django + protection CSRF). Le même compte ouvre `/admin`.

## Fonctionnalités

- **Tableau de bord** : disponibilité, valeur du stock, péremptions à 90 jours, flux entrées/sorties, chiffre d'affaires, produits à traiter, commande suggérée.
- **Produits** : catalogue filtrable (état, catégorie, recherche, code-barres), fiche produit avec lots et **photo** (JPG/PNG/WebP, 5 Mo max ; redimensionnée à 800 px et convertie en WebP, métadonnées supprimées). Les photos sont stockées dans `backend/media/`.
- **Mouvements** : entrées (par lot + date de péremption), sorties en **FEFO** (premier périmé, premier sorti), ajustements d'inventaire. Les sorties au-delà du stock sont refusées.
- **Péremptions** : lots regroupés par échéance, sortie en un clic des lots périmés.
- **Fournisseurs** : coordonnées et délais de livraison.

## API

| Endpoint | Description |
| --- | --- |
| `GET /api/dashboard/` | Indicateurs agrégés |
| `/api/products/` | CRUD — filtres `q`, `status` (ok/low/out), `category`, `supplier` |
| `/api/movements/` | Liste + création — filtres `type`, `product`, `q` |
| `GET /api/lots/?within=90` | Lots en stock expirant sous N jours |
| `/api/categories/`, `/api/suppliers/` | CRUD |

## Tests

```bash
cd backend
.venv\Scripts\python manage.py test stock
```

24 tests : connexion et CSRF, limite de tentatives, entrées, sorties FEFO, contrôle du stock, ajustements,
filtres produits, archivage, photos (redimensionnement, faux fichiers, nettoyage), tableau de bord, sauvegarde/restauration.

## Mise en production

Une seule application Django sert tout : l'API, l'admin, les photos et l'interface React compilée.

### 1. Configurer

```bash
cd backend
copy .env.example .env
```

Dans `backend/.env` :

| Variable | Valeur |
| --- | --- |
| `DJANGO_SECRET_KEY` | une clé longue et secrète : `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DJANGO_DEBUG` | `False` |
| `DJANGO_ALLOWED_HOSTS` | domaine et/ou IP du serveur, ex. `parastock.mondomaine.tn,192.168.1.20` |
| `DJANGO_TRUSTED_ORIGINS` | adresse complète, ex. `https://parastock.mondomaine.tn` |
| `DJANGO_HTTPS` | `True` dès que le site est en `https://` |
| `DATABASE_URL` | `postgres://parastock:motdepasse@localhost:5432/parastock` (vide = SQLite) |

Sans `DJANGO_SECRET_KEY`, Django refuse de démarrer.

### 2. Construire et préparer

```bash
cd frontend && npm ci && npm run build
cd ../backend
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py collectstatic --noinput
.venv\Scripts\python manage.py check --deploy
```

### 3. Lancer

- **Windows** (PC de la parapharmacie) :
  `.venv\Scripts\waitress-serve --listen=0.0.0.0:8000 config.wsgi:application`
  puis ouvrir `http://<adresse-du-pc>:8000`.
- **Linux** (serveur / VPS) :
  `.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3`
  derrière Nginx (ou Caddy) pour le HTTPS.

Avec Nginx, vous pouvez lui laisser les photos (`DJANGO_SERVE_MEDIA=False`) :

```nginx
location /media/ { alias /chemin/vers/backend/media/; }
location /       { proxy_pass http://127.0.0.1:8000; proxy_set_header Host $host; proxy_set_header X-Forwarded-Proto $scheme; }
```

### 4. PostgreSQL

```sql
CREATE USER parastock WITH PASSWORD 'un-mot-de-passe-solide';
CREATE DATABASE parastock OWNER parastock;
```

Renseigner `DATABASE_URL`, puis `migrate`. Pour reprendre les données de SQLite :
`backup` avec SQLite → changer `DATABASE_URL` → `migrate` → `restore`.

### 5. Sauvegardes

```bash
.venv\Scripts\python manage.py backup                 # backups/parastock-AAAAMMJJ-HHMMSS.zip (données + photos)
.venv\Scripts\python manage.py restore <fichier.zip> --yes   # remplace TOUT par la sauvegarde
```

Les 14 dernières sont conservées (`BACKUP_KEEP`). À planifier chaque soir :

- **Windows** — Planificateur de tâches, action :
  `C:\cheminackend\.venv\Scripts\python.exe C:\cheminackend\manage.py backup`
- **Linux** — `crontab -e` :
  `0 21 * * * cd /opt/parastock/backend && .venv/bin/python manage.py backup`

Copiez régulièrement le dossier `backups/` hors de la machine (clé USB, cloud).

### Checklist

- [ ] Mot de passe du compte `pharmacien` changé
- [ ] `backend/.env` rempli, `DJANGO_DEBUG=False`
- [ ] `check --deploy` sans avertissement (avec `DJANGO_HTTPS=True`)
- [ ] PostgreSQL configuré
- [ ] Sauvegarde planifiée et testée (restauration comprise)

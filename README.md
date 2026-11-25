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
.venv\Scripts\python manage.py seed          # comptes admin + vendeuse et données de départ (--reset pour recommencer)
.venv\Scripts\python manage.py runserver

# 2. Interface React (port 5173) — dans un autre terminal
cd frontend
npm install
npm run dev
```

Ouvrir http://localhost:5173. Vite redirige `/api` vers Django.

## Comptes et rôles

Deux rôles :

- **Administrateur** (`pharmacien`, ou tout superutilisateur Django) : tout, y compris les comptes, les
  paramètres de la société, le journal d'audit, les ajustements de stock, l'annulation des factures et
  l'archivage des produits. Il ouvre aussi `/admin`.
- **Vendeuse** (tout autre compte actif) : ventes et factures, clients, fiches produits et prix,
  bons de réception, prêts et emprunts entre parapharmacies, registre des mouvements et export CSV.

`seed` crée `pharmacien` (admin) et `vendeuse` s'ils n'existent pas, avec les mots de passe des variables
`PARASTOCK_ADMIN_PASSWORD` et `PARASTOCK_VENDEUSE_PASSWORD`, ou à défaut des mots de passe tirés au sort
affichés une seule fois. Les comptes se gèrent ensuite dans **Administration → Utilisateurs**.

Toute l'API exige d'être connecté (session Django + protection CSRF) ; une action interdite au rôle répond 403.

## Fonctionnalités

- **Tableau de bord** : disponibilité, péremptions à 90 jours, flux entrées/sorties, produits à traiter,
  commande suggérée. Valeur du stock et chiffre d'affaires : administrateur seulement.
- **Produits** : catalogue filtrable, fiche avec description, lots, **photo** (JPG/PNG/WebP, 5 Mo max,
  convertie en WebP 800 px) et **historique des prix** (qui, quand, ancien → nouveau prix).
- **Factures** : client (numéro CLT-00001 automatique, matricule fiscal facultatif), prix TTC, HT/TVA par
  taux, montant en lettres, QR code (JSON : n°, date, client, HT, TVA, TTC, matricule de la société).
  Impression A4 directe ou PDF téléchargé sans Internet. Annulation (admin) : le stock revient dans ses lots.
- **Réceptions** : bons de réception fournisseur en brouillon, puis validation qui fait entrer le stock.
- **Prêts et emprunts** entre parapharmacies, retours partiels, soldes par partenaire, alerte des prêts
  ouverts depuis plus de N jours (paramètre, 15 par défaut).
- **Mouvements** : registre complet (réception, vente, annulation, prêt, emprunt, retours, ajustement),
  filtres date / type / produit / partenaire / utilisateur, export CSV pour Excel.
- **Règle du stock** : il ne bouge que par un mouvement, dans une transaction, en FEFO (premier périmé,
  premier sorti, jamais un lot périmé vendu ou prêté). Toute sortie qui rendrait le stock négatif est refusée.
- **Journal d'audit** (admin) : prix, réceptions, prêts et retours, ajustements, comptes et rôles, paramètres.
- **Paramètres** (admin) : nom, adresse, téléphone et matricule fiscal de la société, alerte des prêts.

## API

| Endpoint | Description |
| --- | --- |
| `GET /api/dashboard/` | Indicateurs (montants réservés à l'admin) |
| `/api/products/` | CRUD (suppression : admin) — `q`, `status`, `category`, `supplier` ; `…/{id}/price-history/` |
| `/api/invoices/` | Liste, création, détail (QR) ; `POST …/{id}/cancel/` (admin) |
| `/api/clients/` | Liste, création, modification — `q` |
| `/api/receipts/` | Bons de réception ; `POST …/{id}/validate/` |
| `/api/partners/`, `GET /api/partners/balances/` | Parapharmacies partenaires et soldes |
| `/api/loans/` | Prêts / emprunts ; `POST …/{id}/returns/` |
| `/api/movements/` | Registre — `type`, `product`, `partner`, `user`, `date_from`, `date_to`, `q` ; `…/export/` (CSV) ; `POST` = ajustement (admin) |
| `/api/users/`, `/api/settings/`, `/api/audit/` | Administration (admin) |
| `GET /api/lots/?within=90` | Lots en stock expirant sous N jours |
| `/api/categories/`, `/api/suppliers/` | Lecture pour tous, écriture admin |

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

- [ ] Mots de passe des comptes `pharmacien` et `vendeuse` changés
- [ ] Coordonnées et matricule fiscal saisis dans Administration → Paramètres
- [ ] `backend/.env` rempli, `DJANGO_DEBUG=False`
- [ ] `check --deploy` sans avertissement (avec `DJANGO_HTTPS=True`)
- [ ] PostgreSQL configuré
- [ ] Sauvegarde planifiée et testée (restauration comprise)

# Mimosa Para — carte des fonctionnalités

Gestion de stock pour parapharmacie (produits, lots, péremptions, mouvements, fournisseurs) · Stack : Django 5.2 + Django REST Framework, React 19 + Vite 6, SQLite · Généré le 17 novembre 2026

## En bref

6 écrans · 12 routes d'API · 5 modèles de données (+ utilisateur Django) · 3 commandes de gestion · 24 tests · 1 compte utilisateur.
Le cœur du métier fonctionne de bout en bout ✅. Il reste quelques écrans d'administration absents de l'interface et la configuration de production à faire (voir [Manques et points à traiter](#manques-et-points-à-traiter)).

## Fonctionnalités

### Connexion

| Fonctionnalité | Ce qu'elle fait | Où | État |
| --- | --- | --- | --- |
| Se connecter | Formulaire identifiant + mot de passe, affichage du mot de passe, message d'erreur clair | [Login.jsx:14](frontend/src/pages/Login.jsx:14) · `POST /api/auth/login/` | ✅ |
| Rester connecté | Session de 12 h, vérifiée au chargement de l'app | [App.jsx:20](frontend/src/App.jsx:20) · `GET /api/auth/me/` | ✅ |
| Session expirée | Toute réponse 401/403 renvoie à l'écran de connexion | [api.js:20](frontend/src/lib/api.js:20) | ✅ |
| Se déconnecter | Bouton dans la barre du haut | [Layout.jsx:100](frontend/src/components/Layout.jsx:100) · `POST /api/auth/logout/` | ✅ |
| Limite de tentatives | 10 essais de connexion par minute | [auth_views.py:11](backend/stock/auth_views.py:11) | ✅ |

### Tableau de bord

| Fonctionnalité | Ce qu'elle fait | Où | État |
| --- | --- | --- | --- |
| Disponibilité des produits | % de références en rayon + plaquette blister (en stock / bas / rupture) | [Dashboard.jsx:53](frontend/src/pages/Dashboard.jsx:53) | ✅ |
| Valeur du stock | Valeur d'achat, valeur de vente, marge potentielle, répartition par catégorie | [Dashboard.jsx:78](frontend/src/pages/Dashboard.jsx:78) | ✅ |
| Péremptions à 90 jours | Nombre de lots, valeur à écouler, lots déjà périmés | [Dashboard.jsx:99](frontend/src/pages/Dashboard.jsx:99) | ✅ |
| Flux de stock | Entrées / sorties par mois sur 6 mois (barres avec info-bulle) | [Dashboard.jsx:122](frontend/src/pages/Dashboard.jsx:122) · [Charts.jsx:5](frontend/src/components/Charts.jsx:5) | ✅ |
| Chiffre d'affaires | Courbe mensuelle, mois en cours en pointillés | [Dashboard.jsx:145](frontend/src/pages/Dashboard.jsx:145) · [Charts.jsx:54](frontend/src/components/Charts.jsx:54) | ✅ |
| Bandeau ventes 30 jours | Ventes et unités vendues, évolution vs 30 jours précédents, meilleure rotation | [Dashboard.jsx:152](frontend/src/pages/Dashboard.jsx:152) | ✅ |
| À traiter | Ruptures, stocks bas et lots proches de péremption, avec priorité | [Dashboard.jsx:177](frontend/src/pages/Dashboard.jsx:177) | ✅ |
| Commande suggérée | Quantités pour revenir au stock maximum + coût estimé | [Dashboard.jsx:218](frontend/src/pages/Dashboard.jsx:218) | 🟡 affichage seul : pas de bon de commande ni d'export |
| Calculs | Tous les indicateurs sont calculés côté serveur | [views.py:127](backend/stock/views.py:127) · `GET /api/dashboard/` | ✅ |

### Produits

| Fonctionnalité | Ce qu'elle fait | Où | État |
| --- | --- | --- | --- |
| Catalogue | Tableau avec niveau de stock en blister, quantité, prochaine péremption, prix, état | [Products.jsx:16](frontend/src/pages/Products.jsx:16) · `GET /api/products/` | ✅ |
| Recherche et filtres | Nom, marque, code-barres ; état (en stock / bas / rupture) ; catégorie | [Products.jsx:78](frontend/src/pages/Products.jsx:78) · [views.py:47](backend/stock/views.py:47) | ✅ |
| Recherche globale | Barre du haut → page Produits filtrée | [Layout.jsx:81](frontend/src/components/Layout.jsx:81) | ✅ |
| Ajouter / modifier | Nom, marque, EAN, catégorie, fournisseur, prix (marge calculée), seuils, emplacement | [Products.jsx:258](frontend/src/pages/Products.jsx:258) · `POST/PATCH /api/products/` | ✅ |
| Photo du produit | Glisser-déposer ou choisir, changer, retirer ; JPG/PNG/WebP 5 Mo max, redimensionnée en WebP 800 px | [Products.jsx:179](frontend/src/pages/Products.jsx:179) · [views.py:66](backend/stock/views.py:66) · [images.py:9](backend/stock/images.py:9) | ✅ |
| Lots d'un produit | Liste des lots en stock avec date de péremption colorée | [Products.jsx:355](frontend/src/pages/Products.jsx:355) | ✅ |
| Retirer du catalogue | Archive si le produit a un historique, supprime sinon | [Products.jsx:279](frontend/src/pages/Products.jsx:279) · [views.py:79](backend/stock/views.py:79) | 🟡 les produits archivés ne sont plus visibles ni restaurables dans l'app |
| État du stock | Rupture (0), stock bas (≤ seuil), en stock | [models.py:78](backend/stock/models.py:78) | ✅ |

### Mouvements de stock

| Fonctionnalité | Ce qu'elle fait | Où | État |
| --- | --- | --- | --- |
| Entrée | Réception fournisseur ou retour client, nouveau lot (n° + date de péremption) ou lot existant | [MovementModal.jsx:52](frontend/src/components/MovementModal.jsx:52) · `POST /api/movements/` | ✅ |
| Sortie | Vente, périmé, casse ; lot choisi ou automatique en FEFO (premier périmé, premier sorti) | [serializers.py:135](backend/stock/serializers.py:135) | ✅ |
| Contrôle du stock | Refuse une sortie supérieure au disponible avec message clair | [serializers.py:104](backend/stock/serializers.py:104) | ✅ |
| Ajustement d'inventaire | Écart + ou − sur un lot | [serializers.py:109](backend/stock/serializers.py:109) | ✅ |
| Registre | Historique groupé par jour, filtres type + recherche produit, montant par ligne | [Movements.jsx:15](frontend/src/pages/Movements.jsx:15) · `GET /api/movements/` | 🟡 limité aux 150 derniers mouvements, pas de filtre par date ni d'export |
| Raccourcis | Bouton « Nouveau mouvement » sur le tableau de bord, icône par produit | [Products.jsx:16](frontend/src/pages/Products.jsx:16) · [App.jsx:58](frontend/src/App.jsx:58) | ✅ |

### Péremptions

| Fonctionnalité | Ce qu'elle fait | Où | État |
| --- | --- | --- | --- |
| Suivi par échéance | Lots groupés : périmés, < 30 j, 30–90 j, 3–6 mois, avec jours restants | [Expiry.jsx:6](frontend/src/pages/Expiry.jsx:6) · `GET /api/lots/?within=180` | ✅ |
| Sortir un lot du stock | Un clic préremplit une sortie « Produit périmé » pour le lot | [Expiry.jsx:62](frontend/src/pages/Expiry.jsx:62) | ✅ |
| Cloche d'alerte | Mène à la page Péremptions | [Layout.jsx:91](frontend/src/components/Layout.jsx:91) | 🟡 pastille toujours affichée, pas de vraies notifications |

### Fournisseurs

| Fonctionnalité | Ce qu'elle fait | Où | État |
| --- | --- | --- | --- |
| Liste | Cartes avec contact, téléphone, e-mail, ville, délai de livraison, nb de produits | [Suppliers.jsx:6](frontend/src/pages/Suppliers.jsx:6) · `GET /api/suppliers/` | ✅ |
| Ajouter / modifier | Formulaire fournisseur | [Suppliers.jsx:65](frontend/src/pages/Suppliers.jsx:65) · `POST/PATCH /api/suppliers/` | ✅ |
| Supprimer | Prévu dans l'API | `DELETE /api/suppliers/{id}/` | 🟡 pas de bouton dans l'app |

### Catégories

| Fonctionnalité | Ce qu'elle fait | Où | État |
| --- | --- | --- | --- |
| Gérer les catégories | Nom + couleur | [views.py:34](backend/stock/views.py:34) · `/api/categories/` · admin Django | 🟡 pas d'écran dans l'app : uniquement via `/admin` |

### Administration et identité

| Fonctionnalité | Ce qu'elle fait | Où | État |
| --- | --- | --- | --- |
| Admin Django | Produits (avec lots), mouvements, catégories, fournisseurs | [admin.py](backend/stock/admin.py) · lien dans la barre latérale | ✅ |
| Signature | « Conçu et développé par Ghaith Chaabi » (barre latérale + connexion) | [Layout.jsx:27](frontend/src/components/Layout.jsx:27) | ✅ |
| Responsive | Menu latéral repliable, mise en page mobile | [index.css](frontend/src/index.css) | ✅ |

## Écrans

| Route | Composant | Contenu |
| --- | --- | --- |
| (non connecté) | [Login.jsx](frontend/src/pages/Login.jsx) | Formulaire de connexion, illustration blister |
| `/` | [Dashboard.jsx](frontend/src/pages/Dashboard.jsx) | Indicateurs, graphiques, à traiter, commande suggérée |
| `/produits` | [Products.jsx](frontend/src/pages/Products.jsx) | Catalogue, filtres, fiche produit + photo + lots (`?q=`, `?status=`, `?category=`, `?open=`) |
| `/mouvements` | [Movements.jsx](frontend/src/pages/Movements.jsx) | Registre des mouvements |
| `/peremptions` | [Expiry.jsx](frontend/src/pages/Expiry.jsx) | Lots par échéance |
| `/fournisseurs` | [Suppliers.jsx](frontend/src/pages/Suppliers.jsx) | Fournisseurs |
| (fenêtre) | [MovementModal.jsx](frontend/src/components/MovementModal.jsx) | Nouveau mouvement, ouvrable depuis plusieurs pages |

## API

Toutes les routes exigent d'être connecté, sauf `auth/me` et `auth/login`. Routes déclarées dans [urls.py](backend/config/urls.py).

| Méthode | Route | Rôle |
| --- | --- | --- |
| GET | `/api/auth/me/` | Utilisateur courant (401 sinon), dépose le cookie CSRF |
| POST | `/api/auth/login/` | Connexion (10/min) |
| POST | `/api/auth/logout/` | Déconnexion |
| GET | `/api/dashboard/` | Tous les indicateurs du tableau de bord |
| GET, POST | `/api/products/` | Liste filtrable (`q`, `status`, `category`, `supplier`), création |
| GET, PUT, PATCH, DELETE | `/api/products/{id}/` | Détail, modification, archivage/suppression |
| POST, DELETE | `/api/products/{id}/image/` | Envoyer / retirer la photo |
| GET | `/api/lots/` · `/api/lots/{id}/` | Lots en stock (`within=N` jours) — lecture seule |
| GET, POST | `/api/movements/` | Registre (`type`, `product`, `q`, `limit`), création |
| CRUD | `/api/categories/` | Catégories |
| CRUD | `/api/suppliers/` | Fournisseurs |
| — | `/admin/` | Admin Django |

## Modèle de données

Défini dans [models.py](backend/stock/models.py).

| Modèle | Champs clés | Relations |
| --- | --- | --- |
| `Category` | nom (unique), couleur | → produits |
| `Supplier` | nom, contact, téléphone, e-mail, ville, délai de livraison | → produits |
| `Product` | nom, marque, code-barres (unique), prix d'achat/vente, stock min/max, emplacement, photo, actif | catégorie (protégée), fournisseur (optionnel) ; quantité = somme des lots |
| `Lot` | n° de lot, date de péremption, quantité, date de réception | produit ; unique (produit, n° de lot) |
| `StockMovement` | type (entrée/sortie/ajustement), motif, quantité, prix unitaire, note, date | produit, lot |
| `User` (Django) | un seul compte : `pharmacien` | — |

## Commandes, tâches et scripts

| Commande | Rôle |
| --- | --- |
| `python manage.py backup [--keep N]` | Sauvegarde données + photos en .zip — [backup.py](backend/stock/management/commands/backup.py) |
| `python manage.py restore <zip> --yes` | Restaure une sauvegarde (remplace tout) — [restore.py](backend/stock/management/commands/restore.py) |
| `python manage.py test stock` | 24 tests automatisés — [tests.py](backend/stock/tests.py) |
| `python manage.py seed [--reset]` | Crée le compte `pharmacien` et 30 produits de démonstration avec 6 mois d'historique — [seed.py:82](backend/stock/management/commands/seed.py:82) |
| `python manage.py changepassword pharmacien` | Changer le mot de passe |
| `npm run dev` / `build` / `lint` / `preview` | Front-end Vite — [package.json](frontend/package.json) |
| Lancement local | [.claude/launch.json](.claude/launch.json) : `django-api` (8000) et `parastock-web` (5173) |

Aucune tâche planifiée ni file d'attente.

## Authentification et sécurité

- Session Django, cookie `HttpOnly`, `SameSite=Lax`, durée 12 h — [settings.py:139](backend/config/settings.py:139)
- Protection CSRF sur toutes les écritures (en-tête `X-CSRFToken`) — [api.js](frontend/src/lib/api.js)
- `IsAuthenticated` par défaut sur l'API
- Limite de 10 tentatives de connexion/minute
- Photos : type, poids et contenu vérifiés, nom aléatoire, ré-encodage WebP (métadonnées supprimées)
- CORS limité à `localhost:5173` — [settings.py:128](backend/config/settings.py:128)
- Un seul compte, pas de rôles (choix voulu)

## Intégrations et configuration

- Aucun service externe (paiement, e-mail, stockage cloud).
- Polices Google Fonts (Bricolage Grotesque, Figtree) — [index.html](frontend/index.html)
- Proxy Vite `/api` et `/media` → Django — [vite.config.js](frontend/vite.config.js)
- Photos stockées dans `backend/media/`, servies par Django en mode `DEBUG` seulement — [urls.py:26](backend/config/urls.py:26)
- Fuseau `Africa/Tunis`, langue `fr-fr`, devise affichée en DT

## Manques et points à traiter

**Mise en production** — traité le 17 novembre 2026 ✅

1. ~~`DEBUG` et `SECRET_KEY` en clair~~ → variables d'environnement, Django refuse de démarrer sans clé — [settings.py](backend/config/settings.py), [.env.example](backend/.env.example).
2. ~~`ALLOWED_HOSTS` vide~~ → `DJANGO_ALLOWED_HOSTS`.
3. ~~Photos non servies sans `DEBUG`~~ → servies par Django (`DJANGO_SERVE_MEDIA`) ou Nginx ; l'interface React compilée et l'admin sont servis par Django + WhiteNoise — [urls.py](backend/config/urls.py).
4. ~~SQLite seulement~~ → PostgreSQL via `DATABASE_URL`.
5. ~~Aucun test~~ → 24 tests — [tests.py](backend/stock/tests.py).
6. ~~Pas de sauvegarde~~ → `manage.py backup` / `restore` — [backup.py](backend/stock/management/commands/backup.py), [restore.py](backend/stock/management/commands/restore.py).

Reste à faire au moment du déploiement : remplir `.env`, choisir le serveur, planifier la sauvegarde (voir le [README](README.md#mise-en-production)).

**Fonctionnalités partielles**

7. Catégories : pas d'écran dans l'app (seulement `/admin`).
8. Commande suggérée : pas de bon de commande ni d'export PDF/Excel.
9. Registre des mouvements : limité à 150 lignes, pas de filtre par date ni d'export.
10. Produits archivés : invisibles et non restaurables dans l'app.
11. Fournisseurs : pas de suppression dans l'app.
12. Cloche d'alerte : pastille rouge permanente, pas de vraies notifications.

**Remarques mineures**

- Le lien « Administration Django » pointe en dur vers `127.0.0.1:8000` — [Layout.jsx:70](frontend/src/components/Layout.jsx:70).
- La fenêtre de mouvement charge tout le catalogue à chaque ouverture — à surveiller au-delà de quelques milliers de produits.
- `api.product(id)` est défini mais pas utilisé — [api.js](frontend/src/lib/api.js).
- Aucun commentaire `TODO` / `FIXME` dans le code.

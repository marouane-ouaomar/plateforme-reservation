# Escale : plateforme de réservation d'hôtels (PostgreSQL + MongoDB)

[Télécharger le rapport final au format Word](docs/Rapport_Projet_Plateforme_Reservation_Ouaomar_Marouane.docx)

Projet de bases de données (Master M1). L'application permet de **rechercher un hôtel par ville, dates, prix et note, puis de réserver une chambre sans conflit**.

| Base | Rôle |
|---|---|
| **PostgreSQL** | chambres, tarifs par période, réservations, paiements ; contrainte d'exclusion qui interdit deux réservations d'une même chambre sur des dates qui se chevauchent |
| **MongoDB** | fiches hôtels (équipements, photos, localisation GeoJSON) et avis clients ; agrégations et recherche d'hôtels proches |

Les deux bases sont déployées avec Docker Compose et utilisées par une même application Python (FastAPI) qui sert aussi l'interface web.

Une recherche commence dans MongoDB pour sélectionner les hôtels selon la ville et la note. FastAPI transmet leurs identifiants à PostgreSQL, qui vérifie la disponibilité et calcule le prix de chaque nuit. À la réservation, PostgreSQL enregistre le séjour et son paiement simulé dans une seule transaction. La période est semi-ouverte : une chambre libérée le matin du départ peut être réservée pour la nuit suivante.

La clé `hotel.hotel_id` correspond au champ `_id` de la fiche MongoDB. Le script [de réconciliation](scripts/reconcile.py) détecte les écarts entre les deux bases. Les [choix de modélisation](ARCHITECTURE.md) et le [schéma SQL](db/postgres/01_schema.sql) détaillent cette répartition.

## Démarrage rapide (Docker)

Prérequis : Docker Desktop (ou Docker Engine + Compose v2).

Exécutez les commandes depuis la racine du dépôt. Sous PowerShell, copiez la configuration avec `Copy-Item .env.example .env`.

```bash
cp .env.example .env          # adaptez les mots de passe si besoin
docker compose up -d --build
```

Au premier démarrage, l'application crée le schéma et les index, puis génère le jeu de données (300 hôtels, 2 184 chambres, 50 000 réservations, ~8 800 avis) : comptez environ une minute. Suivez l'avancement avec `docker compose logs -f api`.

- Interface web : <http://localhost:8000>
- Documentation de l'API (Swagger) : <http://localhost:8000/api/docs>
- PostgreSQL : `localhost:5433` (utilisateur et mot de passe du fichier `.env`)
- MongoDB : `localhost:27018`

> Les ports 5433 et 27018 évitent un conflit avec des conteneurs PostgreSQL/MongoDB déjà lancés sur 5432/27017. Modifiez `POSTGRES_PORT` et `MONGO_PORT` dans `.env` si vous préférez d'autres ports.

### Réutiliser vos conteneurs PostgreSQL (5432) et MongoDB (27017) existants

```bash
# .env : POSTGRES_PASSWORD et MONGO_PASSWORD = ceux de vos conteneurs existants
docker compose -f docker-compose.existing.yml up -d --build
```

Seule l'application est démarrée. Elle crée la base `booking` dans votre PostgreSQL (l'extension `btree_gist` est incluse dans l'image officielle) et la base `booking` dans votre MongoDB. Vos autres bases ne sont pas modifiées.

## Commandes utiles

```bash
# recharger le jeu de données (vide les deux bases « booking »)
docker compose exec api python scripts/seed.py --reset

# tests d'intégration (14 tests)
docker compose exec api pytest -q

# accès concurrents : 50 clients réservent la même chambre en même temps
docker compose exec api python scripts/concurrency_test.py --base-url http://localhost:8000 --threads 50

# mesures de performance (SQL, MongoDB, agrégations)
docker compose exec api python scripts/benchmark.py

# cohérence PostgreSQL <-> MongoDB (--fix répare)
docker compose exec api python scripts/reconcile.py
```

Pour arrêter la plateforme en conservant les données, utilisez `docker compose down`. Au prochain démarrage, Compose réutilise les volumes PostgreSQL et MongoDB.

## Exécution sans Docker (développement)

```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r requirements.txt
export POSTGRES_DSN=postgresql://postgres:MOT_DE_PASSE@localhost:5432/booking
export MONGO_URL=mongodb://localhost:27017             # ajoutez utilisateur:mot_de_passe@ et ?authSource=admin si l'authentification est active
python scripts/seed.py --reset
uvicorn app.main:app --reload
```

## Parcours de démonstration

1. Page d'accueil : saisir `Marrakech`, des dates futures, 2 voyageurs, puis filtrer par note (4 et plus) et prix maximum.
2. Ouvrir un hôtel : photos, équipements, chambres libres avec prix exact du séjour, répartition des avis, établissements proches (rayon 15 km, `$geoNear`).
3. Réserver une chambre, puis tenter de réserver la même sur les mêmes dates : l'API répond 409 (contrainte d'exclusion).
4. « Ma réservation » : boutons de démonstration (séjour à venir / terminé) pour annuler ou publier un avis.
5. « Statistiques » : taux d'occupation (par mois, par ville), classement des hôtels par moyenne bayésienne, contrôle de cohérence des deux bases.

La case « simuler un refus de paiement » de la fenêtre de réservation (mode démonstration) illustre l'atomicité : aucune ligne n'est créée.

## Structure du dépôt

```
app/                 API FastAPI : services/ (disponibilites, hotels, avis, reservations, stats, coherence)
db/postgres/         01_schema.sql (tables, contraintes d'exclusion, fonction taux_occupation)
scripts/             seed.py, concurrency_test.py, benchmark.py, reconcile.py, autoseed.py
tests/               tests d'intégration (pytest)
web/                 interface (HTML, CSS, JavaScript sans dépendance)
docker-compose.yml   PostgreSQL + MongoDB + application
ARCHITECTURE.md      architecture, choix techniques, modèles de données
```

## Variables d'environnement

| Variable | Défaut | Rôle |
|---|---|---|
| `POSTGRES_DSN` | voir `app/config.py` | connexion PostgreSQL |
| `MONGO_URL`, `MONGO_DB` | `mongodb://localhost:27017`, `booking` | connexion MongoDB |
| `AUTO_SEED` | `1` | charge le jeu de données si les bases sont vides |
| `ENABLE_TEST_FLAGS` | `1` | active la simulation d'échecs (paiement, MongoDB) pour les tests ; à désactiver en production |
| `ENABLE_DEMO` | `1` | boutons de démonstration de la page « Ma réservation » |

## Limites connues

Voir les [limites de l’architecture](ARCHITECTURE.md) : paiement simulé, pas de transaction distribuée entre les deux bases (cohérence éventuelle réparée par `reconcile.py`), photos générées, authentification minimale (code de réservation + e-mail).

# Architecture et choix techniques

## 1. Vue d'ensemble

```
Navigateur (HTML/CSS/JS)
        │  HTTP/JSON
        ▼
┌──────────────────────────────┐
│ Application FastAPI (Python) │  services : recherche, réservation, avis, stats, cohérence
└───────┬──────────────┬───────┘
        │ psycopg 3    │ PyMongo
        ▼              ▼
  PostgreSQL 15     MongoDB 8.0
  (vérité sur les   (fiches riches,
   disponibilités)   avis, géo)
```

L'identifiant `hotel_id` est **commun** aux deux bases : c'est la clé primaire de `hotel` (PostgreSQL) et le `_id` de la fiche (MongoDB).

## 2. Technologies

| Couche | Technologie | Justification |
|---|---|---|
| Base relationnelle | PostgreSQL 15 + extension `btree_gist` | types `daterange`, contraintes d'exclusion, transactions ACID |
| Base documentaire | MongoDB 8.0 | documents hétérogènes et imbriqués, index `2dsphere`, pipelines d'agrégation |
| API | Python 3.12, FastAPI, Uvicorn | validation Pydantic, documentation OpenAPI automatique |
| Pilotes | psycopg 3 (pool de connexions), PyMongo | accès natifs, `COPY` pour le chargement massif |
| Interface | HTML, CSS, JavaScript sans framework | aucune dépendance de build, DOM construit sans `innerHTML` |
| Déploiement | Docker Compose | une commande pour les deux bases et l'application |
| Tests | pytest, `scripts/concurrency_test.py` | intégration et concurrence |

## 3. Rôle de chaque base

**PostgreSQL porte ce qui doit être exact** : chambres, tarifs par période, réservations, paiements. Les requêtes servies : chambres libres sur une période, prix du séjour, réservation transactionnelle, annulation, taux d'occupation. Il garantit par une contrainte d'exclusion qu'une chambre n'est jamais vendue deux fois sur la même nuit, quel que soit le nombre de clients simultanés.

**MongoDB porte ce qui est riche et variable** : fiche de l'hôtel (équipements, photos, description, localisation GeoJSON) et avis (notes par critère, commentaires). Les requêtes servies : filtre par ville / note / équipements, hôtels proches (`$geoNear`), agrégations d'avis (`$facet`, `$lookup`, `$setWindowFields`). Une fiche se lit en un seul document, sans jointure.

**Pourquoi une seule base ne suffirait pas.** En SQL seul, les équipements, photos et avis imposeraient des tables de jointure et des colonnes optionnelles, et la recherche géographique et les agrégations d'avis seraient moins naturelles. En MongoDB seul, l'absence de contrainte d'exclusion obligerait à contrôler les chevauchements dans le code applicatif, ce qui est exposé aux courses entre requêtes concurrentes (voir le scénario D de `concurrency_test.py` : 37 à 46 doubles réservations acceptées sur 40 à 50 requêtes simultanées quand la contrainte est absente).

## 4. Modèles de données

### PostgreSQL (`db/postgres/01_schema.sql`)

| Table | Colonnes principales | Contraintes clés |
|---|---|---|
| `hotel` | `hotel_id` (PK), `statut` (`EN_CREATION`, `ACTIF`, `SUSPENDU`) | ancre de l'identifiant commun |
| `chambre` | `chambre_id`, `hotel_id` (FK), `numero`, `categorie`, `capacite` | `UNIQUE (hotel_id, numero)` |
| `tarif_periode` | `chambre_id` (FK), `periode` (`daterange`), `prix_nuit`, `libelle` | **`EXCLUDE USING gist (chambre_id WITH =, periode WITH &&)`** : pas de tarifs qui se chevauchent |
| `reservation` | `code`, `chambre_id` (FK), `date_arrivee`, `date_depart`, `nb_voyageurs`, `nom_client`, `email_client`, `statut`, `montant_total`, `periode` (colonne générée) | **`EXCLUDE USING gist (chambre_id WITH =, periode WITH &&) WHERE (statut = 'CONFIRMEE')`**, `CHECK (date_depart > date_arrivee)` |
| `paiement` | `reservation_id` (FK), `montant`, `mode`, `statut` | une ligne par réservation |

La période est semi-ouverte `[arrivée, départ[` : la nuit du départ reste libre, donc une réservation peut commencer le jour où une autre se termine. L'exclusion est **partielle** : une réservation annulée ne bloque plus la chambre.

Fonction `taux_occupation(début, fin)` : nuitées vendues ÷ (chambres × nuits de la période), par hôtel.

### MongoDB (base `booking`)

Collection `hotels` :

```json
{
  "_id": 175, "nom": "Hôtel Vagues", "type": "Hôtel", "ville": "Rabat", "ville_norm": "rabat",
  "etoiles": 4, "adresse": "5 boulevard Ibn Batouta, Rabat", "description": "…",
  "equipements": [{"code": "piscine", "libelle": "Piscine", "categorie": "Loisirs"}],
  "photos": [{"url": "/media/hotels/175/0.svg", "legende": "Façade", "largeur": 800, "hauteur": 600}],
  "localisation": {"type": "Point", "coordinates": [-6.84, 34.02]},
  "note_moyenne": 4.58, "nb_avis": 45, "statut": "ACTIF"
}
```

Collection `avis` : `hotel_id`, `code_reservation` (lien vers PostgreSQL), `auteur`, `note_globale` (1 à 5), `criteres` (propreté, emplacement, service, confort, rapport qualité-prix), `titre`, `commentaire`, `type_voyageur`, `date_sejour`, `cree_le`.

Index : `2dsphere` sur `localisation` ; `{ville_norm, note_moyenne}` ; `equipements.code` ; `{statut}` ; sur `avis` : `{hotel_id, cree_le}`, `{hotel_id, note_globale}` et **unique** sur `code_reservation` (un avis par séjour).

`note_moyenne` et `nb_avis` sont un **cache dénormalisé** de l'agrégation des avis, pour filtrer et trier les hôtels sans lire les avis.

## 5. Flux principaux

**Recherche** (`GET /api/recherche`) : 1) MongoDB filtre les fiches (ville sans accent ni casse, note minimale, équipements) ; 2) PostgreSQL calcule, pour ces identifiants, les chambres libres sur les dates et leur prix (somme des tarifs par nuit) en une requête ; 3) l'API fusionne, trie et pagine. Sans dates, PostgreSQL renvoie le tarif « à partir de » du jour.

**Réservation** (`POST /api/reservations`) : une transaction PostgreSQL en `READ COMMITTED` : lecture de la chambre, contrôle de capacité, calcul du prix, `INSERT reservation`, `INSERT paiement`. Si la contrainte d'exclusion est violée (SQLSTATE `23P01`), l'API répond `409`. Un échec de paiement annule toute la transaction. Aucun verrou explicite n'est nécessaire : la base arbitre les accès concurrents.

**Avis** (`POST /api/hotels/{id}/avis`) : PostgreSQL vérifie que la réservation existe, correspond à l'e-mail et à l'hôtel, est confirmée et terminée ; MongoDB insère l'avis (index unique) ; la note moyenne de la fiche est recalculée.

## 6. Cohérence entre les deux bases

| Mécanisme | Détail |
|---|---|
| Identifiants communs | `hotel_id` (hôtel) ; `code_reservation` dans les avis (réservation) |
| Création d'un hôtel en trois temps | 1) PostgreSQL : ligne `EN_CREATION` + chambres ; 2) MongoDB : fiche ; 3) PostgreSQL : `ACTIF`. Si l'étape 2 échoue, compensation (suppression de l'ancre) et réponse `502` |
| Panne d'une base | `503` avec message explicite ; l'autre base n'est jamais modifiée seule |
| Avis | PostgreSQL est la source de vérité du séjour ; le cache de note est recalculable (idempotent) |
| Contrôle et réparation | `GET /api/admin/coherence`, `scripts/reconcile.py [--fix]` : ancres sans fiche, fiches sans ancre (masquées `ORPHELIN`), avis sans réservation, notes obsolètes |

Il n'y a pas de transaction distribuée (pas de commit en deux phases entre PostgreSQL et MongoDB) : la cohérence est **éventuelle**, avec détection et réparation. Choix volontaire : les opérations critiques (disponibilités, paiement) restent dans une seule base ACID.

## 7. Concurrence

- Contrainte d'exclusion `gist` : le second `INSERT` concurrent attend la fin de la première transaction puis échoue si elle valide.
- L'index de la contrainte sert aussi à la recherche : `NOT EXISTS (… periode && …)` est exécuté en *Index Only Scan* (voir le rapport).
- `scripts/concurrency_test.py` : A) 50 à 100 clients, même chambre, mêmes dates → 1 succès ; B) 150 demandes sur intervalles chevauchants → 0 chevauchement ; C) échec de paiement → aucune ligne ; D) contre-exemple sans contrainte.

## 8. Interface

Application monopage sans dépendance, servie par FastAPI. Principes : conformité aux Web Interface Guidelines de Vercel (focus visible, libellés, cibles tactiles de 44 px, URL reflétant l'état, `prefers-reduced-motion`, nombres tabulaires, états de chargement et d'erreur, `aria-live`), style inspiré d'Airbnb avec effet de verre dépoli (`backdrop-filter`) sur l'en-tête, la barre de recherche, les filtres et les fenêtres modales, avec repli opaque si non pris en charge.

## 9. Limites

- Paiement simulé (pas de passerelle bancaire) ; l'annulation rembourse sans délai.
- Identification d'un client limitée au couple code de réservation + e-mail : pas de comptes utilisateurs.
- Photos générées (SVG) : à remplacer par un stockage d'images réelles.
- Volume demandé (50 000 réservations pour 2 184 chambres) : le taux d'occupation moyen reste d'environ 22 %.
- Cohérence éventuelle entre les deux bases (voir §6) ; le recalcul concurrent de la note peut être transitoirement obsolète.
- Pas de distinction entre fuseaux horaires (dates calendaires).

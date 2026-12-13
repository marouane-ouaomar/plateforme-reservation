"""Fiches hôtels (MongoDB) + croisement avec les disponibilités (PostgreSQL)."""
import re
import time
from datetime import date

from .. import db
from ..catalogue import EQUIPEMENTS
from ..errors import ApiError
from ..util import normaliser, valider_sejour
from . import disponibilites

TAILLE_PAGE = 24

PROJECTION_CARTE = {
    "nom": 1, "ville": 1, "etoiles": 1, "type": 1, "note_moyenne": 1, "nb_avis": 1,
    "localisation": 1, "photos": {"$slice": 4}, "equipements": {"$slice": 4},
}


PROJECTION_AGREGATION = {
    "nom": 1, "ville": 1, "etoiles": 1, "type": 1, "note_moyenne": 1, "nb_avis": 1, "localisation": 1,
    "photos": {"$slice": ["$photos", 4]}, "equipements": {"$slice": ["$equipements", 4]},
}


def _carte(doc, dispo=None, prix_partir=None, distance_m=None):
    lng, lat = doc["localisation"]["coordinates"]
    carte = {
        "id": doc["_id"],
        "nom": doc["nom"],
        "ville": doc["ville"],
        "type": doc["type"],
        "etoiles": doc["etoiles"],
        "note": doc.get("note_moyenne"),
        "nb_avis": doc.get("nb_avis", 0),
        "photos": [p["url"] for p in doc.get("photos", [])],
        "equipements": [e["libelle"] for e in doc.get("equipements", [])],
        "lat": lat,
        "lng": lng,
    }
    if dispo:
        carte["prix_total"] = dispo["total"]
        carte["prix_nuit"] = dispo["prix_nuit"]
        carte["nb_chambres_libres"] = dispo["nb_libres"]
    elif prix_partir is not None:
        carte["prix_nuit"] = prix_partir
    if distance_m is not None:
        carte["distance_km"] = round(distance_m / 1000, 1)
    return carte


def lister_villes():
    pipeline = [
        {"$match": {"statut": "ACTIF"}},
        {"$group": {"_id": "$ville", "nb": {"$sum": 1}}},
        {"$sort": {"nb": -1, "_id": 1}},
    ]
    return [{"ville": d["_id"], "nb_hotels": d["nb"]} for d in db.hotels().aggregate(pipeline)]


def rechercher(ville, arrivee, depart, voyageurs, prix_min, prix_max, note_min,
               equipements, tri, page):
    """Recherche combinée : filtre fiches (Mongo) puis disponibilités et prix (PostgreSQL)."""
    avec_dates = arrivee is not None or depart is not None
    nuits = valider_sejour(arrivee, depart) if avec_dates else None

    filtre = {"statut": "ACTIF"}
    if ville and ville.strip():
        filtre["ville_norm"] = {"$regex": "^" + re.escape(normaliser(ville))}
    if note_min:
        filtre["note_moyenne"] = {"$gte": note_min}
    codes = [c for c in (equipements or []) if c in EQUIPEMENTS]
    if codes:
        filtre["equipements.code"] = {"$all": codes}

    t0 = time.perf_counter()
    docs = list(db.hotels().find(filtre, PROJECTION_CARTE))
    t_mongo = time.perf_counter() - t0
    par_id = {d["_id"]: d for d in docs}

    t1 = time.perf_counter()
    if avec_dates:
        dispo = disponibilites.une_chambre_par_hotel(par_id.keys(), arrivee, depart, voyageurs, prix_min, prix_max)
        cartes = [_carte(par_id[h], dispo=d) for h, d in dispo.items()]
    else:
        partir = disponibilites.prix_a_partir_de(par_id.keys())
        cartes = []
        for h, doc in par_id.items():
            p = partir.get(h)
            if p is None or (prix_min and p < prix_min) or (prix_max and p > prix_max):
                continue
            cartes.append(_carte(doc, prix_partir=p))
    t_pg = time.perf_counter() - t1

    if tri == "prix_asc":
        cartes.sort(key=lambda c: (c["prix_nuit"], -(c["note"] or 0)))
    elif tri == "prix_desc":
        cartes.sort(key=lambda c: (-c["prix_nuit"], -(c["note"] or 0)))
    elif tri == "note":
        cartes.sort(key=lambda c: (-(c["note"] or 0), -c["nb_avis"]))
    else:
        cartes.sort(key=lambda c: (-((c["note"] or 0) * min(c["nb_avis"], 20) / 20 + c["etoiles"] * 0.05), c["prix_nuit"]))

    total = len(cartes)
    pages = max(1, -(-total // TAILLE_PAGE))
    page = min(max(page, 1), pages)
    debut = (page - 1) * TAILLE_PAGE
    return {
        "total": total,
        "page": page,
        "pages": pages,
        "nuits": nuits,
        "avec_dates": avec_dates,
        "resultats": cartes[debut:debut + TAILLE_PAGE],
        "mesures_ms": {"mongodb": round(t_mongo * 1000, 1), "postgresql": round(t_pg * 1000, 1)},
    }


def fiche(hotel_id: int):
    doc = db.hotels().find_one({"_id": hotel_id, "statut": "ACTIF"})
    if not doc:
        raise ApiError(404, "hotel_introuvable", "Cet établissement n'existe pas ou n'est plus proposé.")
    lng, lat = doc["localisation"]["coordinates"]
    return {
        "id": doc["_id"],
        "nom": doc["nom"],
        "type": doc["type"],
        "ville": doc["ville"],
        "pays": doc.get("pays", "Maroc"),
        "adresse": doc.get("adresse"),
        "etoiles": doc["etoiles"],
        "description": doc.get("description"),
        "equipements": doc.get("equipements", []),
        "photos": doc.get("photos", []),
        "lat": lat,
        "lng": lng,
        "note": doc.get("note_moyenne"),
        "nb_avis": doc.get("nb_avis", 0),
        "politique": doc.get("politique", {}),
        "contact": doc.get("contact", {}),
    }


def resume(hotel_id: int):
    """Nom, ville et première photo : utilisé par les confirmations de réservation."""
    doc = db.hotels().find_one({"_id": hotel_id}, {"nom": 1, "ville": 1, "photos": {"$slice": 1}})
    if not doc:
        return {"id": hotel_id, "nom": f"Hôtel {hotel_id}", "ville": None, "photo": None}
    photos = doc.get("photos") or []
    return {"id": hotel_id, "nom": doc["nom"], "ville": doc["ville"], "photo": photos[0]["url"] if photos else None}


def proches(lat, lng, rayon_km, limite, exclure=None, arrivee=None, depart=None,
            voyageurs=1, prix_max=None):
    """Hôtels autour d'un point (index 2dsphere), filtrés par disponibilité si des dates sont données."""
    requete = {"statut": "ACTIF"}
    if exclure is not None:
        requete["_id"] = {"$ne": exclure}
    pipeline = [
        {"$geoNear": {
            "near": {"type": "Point", "coordinates": [lng, lat]},
            "distanceField": "distance_m",
            "maxDistance": rayon_km * 1000,
            "spherical": True,
            "key": "localisation",
            "query": requete,
        }},
        {"$limit": 60 if arrivee else limite},
        {"$project": PROJECTION_AGREGATION | {"distance_m": 1}},
    ]
    docs = list(db.hotels().aggregate(pipeline))
    if arrivee and depart:
        valider_sejour(arrivee, depart)
        dispo = disponibilites.une_chambre_par_hotel([d["_id"] for d in docs], arrivee, depart, voyageurs, None, prix_max)
        cartes = [_carte(d, dispo=dispo[d["_id"]], distance_m=d["distance_m"]) for d in docs if d["_id"] in dispo]
    else:
        partir = disponibilites.prix_a_partir_de([d["_id"] for d in docs])
        cartes = [_carte(d, prix_partir=partir.get(d["_id"]), distance_m=d["distance_m"]) for d in docs]
    return cartes[:limite]


def proches_de_hotel(hotel_id, rayon_km, limite, arrivee=None, depart=None, voyageurs=1):
    doc = db.hotels().find_one({"_id": hotel_id}, {"localisation": 1})
    if not doc:
        raise ApiError(404, "hotel_introuvable", "Cet établissement n'existe pas.")
    lng, lat = doc["localisation"]["coordinates"]
    return proches(lat, lng, rayon_km, limite, exclure=hotel_id, arrivee=arrivee, depart=depart, voyageurs=voyageurs)

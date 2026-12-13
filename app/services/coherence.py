"""Cohérence PostgreSQL <-> MongoDB : création en deux temps, contrôle et réparation."""
import logging
from datetime import datetime, timezone

from psycopg import errors

from .. import config, db
from ..catalogue import EQUIPEMENTS
from ..errors import ApiError
from ..util import normaliser
from . import avis as avis_service

log = logging.getLogger("coherence")


def creer_hotel(p: dict, simuler_echec_mongo=False):
    """Saga : 1) PostgreSQL EN_CREATION  2) fiche MongoDB  3) PostgreSQL ACTIF. Compensation si échec."""
    hotel_id = p["id"]
    # Étape 1 : réserver l'identifiant commun + créer les chambres (une transaction PostgreSQL).
    try:
        with db.pg() as conn:
            conn.execute("INSERT INTO hotel (hotel_id, statut) VALUES (%s, 'EN_CREATION')", (hotel_id,))
            for i, ch in enumerate(p["chambres"], start=1):
                cid = conn.execute(
                    "INSERT INTO chambre (hotel_id, numero, categorie, capacite) VALUES (%s, %s, %s, %s) RETURNING chambre_id",
                    (hotel_id, str(100 + i), ch["categorie"], ch["capacite"])).fetchone()["chambre_id"]
                conn.execute(
                    """INSERT INTO tarif_periode (chambre_id, periode, prix_nuit, libelle)
                       VALUES (%s, daterange('2026-01-01', '2028-01-01', '[)'), %s, 'Tarif annuel')""",
                    (cid, ch["prix_nuit"]))
    except errors.UniqueViolation:
        raise ApiError(409, "hotel_existant", "Un établissement porte déjà cet identifiant.")
    # Étape 2 : fiche MongoDB.
    fiche = {
        "_id": hotel_id, "nom": p["nom"], "ville": p["ville"], "ville_norm": normaliser(p["ville"]),
        "pays": "Maroc", "adresse": p.get("adresse"), "etoiles": p["etoiles"], "type": p["type"],
        "description": p.get("description", ""),
        "equipements": [{"code": c, "libelle": EQUIPEMENTS[c][0], "categorie": EQUIPEMENTS[c][1]}
                        for c in p.get("equipements", []) if c in EQUIPEMENTS],
        "photos": [], "localisation": {"type": "Point", "coordinates": [p["lng"], p["lat"]]},
        "note_moyenne": None, "nb_avis": 0, "statut": "ACTIF",
        "politique": {"arrivee": "15:00", "depart": "12:00"}, "cree_le": datetime.now(timezone.utc),
    }
    try:
        if simuler_echec_mongo and config.ENABLE_TEST_FLAGS:
            raise RuntimeError("Échec MongoDB simulé")
        db.hotels().insert_one(fiche)
    except Exception as exc:
        log.warning("Échec de l'étape MongoDB pour l'hôtel %s : %s", hotel_id, exc)
        try:  # compensation : retirer l'ancre PostgreSQL
            with db.pg() as conn:
                conn.execute("DELETE FROM hotel WHERE hotel_id = %s", (hotel_id,))
            compensation = "annulee"
        except Exception:
            compensation = "differee"  # la ligne EN_CREATION sera traitée par reconcile
        raise ApiError(502, "synchronisation_echouee",
                       f"La fiche n'a pas pu être enregistrée (compensation : {compensation}). Aucune donnée partielle n'est publiée.")
    # Étape 3 : activation.
    with db.pg() as conn:
        conn.execute("UPDATE hotel SET statut = 'ACTIF' WHERE hotel_id = %s", (hotel_id,))
    return {"id": hotel_id, "statut": "ACTIF", "chambres": len(p["chambres"])}


def verifier():
    with db.pg() as conn:
        pg_hotels = {r["hotel_id"]: r["statut"] for r in conn.execute("SELECT hotel_id, statut FROM hotel")}
    mongo_hotels = {d["_id"]: d for d in db.hotels().find({}, {"statut": 1, "note_moyenne": 1, "nb_avis": 1})}

    pg_sans_fiche = sorted(set(pg_hotels) - set(mongo_hotels))
    fiche_sans_pg = sorted(set(mongo_hotels) - set(pg_hotels))
    en_creation = sorted(h for h, s in pg_hotels.items() if s == "EN_CREATION")

    codes = [d["code_reservation"] for d in db.avis().find({}, {"code_reservation": 1})]
    with db.pg() as conn:
        connus = {r["code"] for r in conn.execute("SELECT code FROM reservation WHERE code = ANY(%s)", (codes,))}
    avis_orphelins = [c for c in codes if c not in connus]

    reel = {d["_id"]: (round(d["m"], 2), d["n"]) for d in db.avis().aggregate(
        [{"$group": {"_id": "$hotel_id", "m": {"$avg": "$note_globale"}, "n": {"$sum": 1}}}])}
    obsoletes = []
    for h, doc in mongo_hotels.items():
        attendu = reel.get(h, (None, 0))
        if doc.get("nb_avis", 0) != attendu[1] or (attendu[0] is not None and abs((doc.get("note_moyenne") or 0) - attendu[0]) > 0.011):
            obsoletes.append(h)
    return {
        "hotels_postgres": len(pg_hotels), "fiches_mongodb": len(mongo_hotels), "avis": len(codes),
        "postgres_sans_fiche": pg_sans_fiche, "fiche_sans_postgres": fiche_sans_pg,
        "hotels_en_creation": en_creation, "avis_sans_reservation": avis_orphelins[:50],
        "nb_avis_sans_reservation": len(avis_orphelins), "notes_obsoletes": obsoletes,
        "coherent": not (pg_sans_fiche or fiche_sans_pg or avis_orphelins or obsoletes),
    }


def reparer():
    rapport = verifier()
    actions = {"hotels_postgres_supprimes": [], "fiches_masquees": [], "notes_recalculees": []}
    with db.pg() as conn:
        for h in set(rapport["postgres_sans_fiche"]):
            conn.execute("DELETE FROM hotel WHERE hotel_id = %s AND statut = 'EN_CREATION'", (h,))
            actions["hotels_postgres_supprimes"].append(h)
    for h in rapport["fiche_sans_postgres"]:
        db.hotels().update_one({"_id": h}, {"$set": {"statut": "ORPHELIN"}})
        actions["fiches_masquees"].append(h)
    for h in rapport["notes_obsoletes"]:
        avis_service.recalculer_note(h)
        actions["notes_recalculees"].append(h)
    return {"avant": rapport, "actions": actions, "apres": verifier()}

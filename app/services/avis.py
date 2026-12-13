"""Avis clients (MongoDB) : saisie vérifiée par PostgreSQL et agrégations."""
import logging
from datetime import date, datetime, timezone

from pymongo.errors import DuplicateKeyError

from .. import db
from ..catalogue import CRITERES, TYPES_VOYAGEUR
from ..errors import ApiError
from ..util import normaliser

log = logging.getLogger("avis")

TAILLE_PAGE_AVIS = 8


# ---------------------------------------------------------------- lecture
def lister(hotel_id, page=1, tri="recent"):
    ordre = {"recent": [("cree_le", -1)], "note_haute": [("note_globale", -1), ("cree_le", -1)],
             "note_basse": [("note_globale", 1), ("cree_le", -1)]}.get(tri, [("cree_le", -1)])
    page = max(page, 1)
    curseur = (db.avis().find({"hotel_id": hotel_id}).sort(ordre)
               .skip((page - 1) * TAILLE_PAGE_AVIS).limit(TAILLE_PAGE_AVIS))
    total = db.avis().count_documents({"hotel_id": hotel_id})
    items = []
    for a in curseur:
        items.append({
            "id": str(a["_id"]),
            "auteur": a.get("auteur", {}).get("prenom", "Voyageur"),
            "pays": a.get("auteur", {}).get("pays"),
            "note": a["note_globale"],
            "titre": a.get("titre"),
            "commentaire": a.get("commentaire"),
            "type_voyageur": a.get("type_voyageur"),
            "date_sejour": a["date_sejour"].date().isoformat() if a.get("date_sejour") else None,
            "reponse": a.get("reponse_hotel"),
        })
    return {"total": total, "page": page, "pages": max(1, -(-total // TAILLE_PAGE_AVIS)), "avis": items}


def synthese(hotel_id):
    """Une seule agrégation $facet : moyenne, répartition, critères, type de voyageur."""
    pipeline = [
        {"$match": {"hotel_id": hotel_id}},
        {"$facet": {
            "global": [{"$group": {
                "_id": None, "moyenne": {"$avg": "$note_globale"}, "nb": {"$sum": 1},
                **{c: {"$avg": f"$criteres.{c}"} for c in CRITERES}}}],
            "repartition": [{"$group": {"_id": "$note_globale", "nb": {"$sum": 1}}}, {"$sort": {"_id": -1}}],
            "par_voyageur": [{"$group": {"_id": "$type_voyageur", "moyenne": {"$avg": "$note_globale"},
                                         "nb": {"$sum": 1}}}, {"$sort": {"nb": -1}}],
        }},
    ]
    res = next(db.avis().aggregate(pipeline), None) or {}
    g = (res.get("global") or [None])[0]
    if not g:
        return {"nb": 0, "moyenne": None, "criteres": {}, "repartition": {str(i): 0 for i in range(5, 0, -1)}, "par_voyageur": []}
    rep = {str(i): 0 for i in range(5, 0, -1)}
    for r in res["repartition"]:
        rep[str(r["_id"])] = r["nb"]
    return {
        "nb": g["nb"],
        "moyenne": round(g["moyenne"], 2),
        "criteres": {c: round(g[c], 2) for c in CRITERES if g.get(c) is not None},
        "repartition": rep,
        "par_voyageur": [{"type": r["_id"], "moyenne": round(r["moyenne"], 2), "nb": r["nb"]} for r in res["par_voyageur"]],
    }


def tendance(hotel_id=None, ville=None):
    """Note moyenne par mois de séjour (hôtel ou ville)."""
    pipeline = []
    if hotel_id is not None:
        pipeline.append({"$match": {"hotel_id": hotel_id}})
    if ville:
        pipeline += [
            {"$lookup": {"from": "hotels", "localField": "hotel_id", "foreignField": "_id", "as": "h"}},
            {"$unwind": "$h"},
            {"$match": {"h.ville_norm": normaliser(ville)}},
        ]
    pipeline += [
        {"$group": {"_id": {"$dateToString": {"format": "%Y-%m", "date": "$date_sejour"}},
                    "moyenne": {"$avg": "$note_globale"}, "nb": {"$sum": 1}}},
        {"$sort": {"_id": 1}},
    ]
    return [{"mois": d["_id"], "moyenne": round(d["moyenne"], 2), "nb": d["nb"]} for d in db.avis().aggregate(pipeline)]


def classement_hotels(ville=None, min_avis=5, limite=10, poids_prior=10):
    """Classement par moyenne bayésienne : (n*m + k*C) / (n + k), C = moyenne générale."""
    globale = next(db.avis().aggregate([{"$group": {"_id": None, "c": {"$avg": "$note_globale"}}}]), {"c": 4.0})["c"]
    pipeline = [
        {"$group": {"_id": "$hotel_id", "moyenne": {"$avg": "$note_globale"}, "nb": {"$sum": 1}}},
        {"$match": {"nb": {"$gte": min_avis}}},
        {"$lookup": {"from": "hotels", "localField": "_id", "foreignField": "_id", "as": "h"}},
        {"$unwind": "$h"},
    ]
    if ville:
        pipeline.append({"$match": {"h.ville_norm": normaliser(ville)}})
    pipeline += [
        {"$addFields": {"score": {"$divide": [
            {"$add": [{"$multiply": ["$nb", "$moyenne"]}, poids_prior * globale]},
            {"$add": ["$nb", poids_prior]}]}}},
        {"$setWindowFields": {"sortBy": {"score": -1}, "output": {"rang": {"$rank": {}}}}},
        {"$sort": {"rang": 1}},
        {"$limit": limite},
        {"$project": {"nom": "$h.nom", "ville": "$h.ville", "etoiles": "$h.etoiles",
                      "moyenne": 1, "nb": 1, "score": 1, "rang": 1}},
    ]
    return [{"rang": d["rang"], "id": d["_id"], "nom": d["nom"], "ville": d["ville"], "etoiles": d["etoiles"],
             "moyenne": round(d["moyenne"], 2), "nb": d["nb"], "score": round(d["score"], 3)}
            for d in db.avis().aggregate(pipeline)]


def classement_villes():
    pipeline = [
        {"$lookup": {"from": "hotels", "localField": "hotel_id", "foreignField": "_id", "as": "h"}},
        {"$unwind": "$h"},
        {"$group": {"_id": "$h.ville", "moyenne": {"$avg": "$note_globale"}, "nb": {"$sum": 1},
                    "hotels": {"$addToSet": "$hotel_id"}}},
        {"$project": {"moyenne": 1, "nb": 1, "nb_hotels": {"$size": "$hotels"}}},
        {"$sort": {"moyenne": -1}},
    ]
    return [{"ville": d["_id"], "moyenne": round(d["moyenne"], 2), "nb": d["nb"], "nb_hotels": d["nb_hotels"]}
            for d in db.avis().aggregate(pipeline)]


# ---------------------------------------------------------------- écriture
def recalculer_note(hotel_id):
    """Recalcule le cache (note_moyenne, nb_avis) de la fiche : idempotent, rejouable."""
    g = next(db.avis().aggregate([
        {"$match": {"hotel_id": hotel_id}},
        {"$group": {"_id": None, "m": {"$avg": "$note_globale"}, "n": {"$sum": 1}}}]), None)
    valeur = {"note_moyenne": round(g["m"], 2), "nb_avis": g["n"]} if g else {"note_moyenne": None, "nb_avis": 0}
    db.hotels().update_one({"_id": hotel_id}, {"$set": valeur})
    return valeur


def publier(hotel_id, code, email, note, criteres, titre, commentaire, type_voyageur):
    if type_voyageur not in TYPES_VOYAGEUR:
        raise ApiError(422, "type_voyageur_invalide", "Type de voyageur inconnu.")
    # 1) PostgreSQL = source de vérité : le séjour doit exister et être terminé.
    with db.pg() as conn:
        r = conn.execute(
            """SELECT r.statut, r.date_arrivee, r.date_depart, r.nom_client, r.email_client, c.hotel_id
               FROM reservation r JOIN chambre c ON c.chambre_id = r.chambre_id
               WHERE r.code = %s""", (code.strip().upper(),)).fetchone()
    if not r or r["email_client"].lower() != email.strip().lower():
        raise ApiError(404, "reservation_introuvable", "Aucune réservation ne correspond à ce code et cet e-mail.")
    if r["hotel_id"] != hotel_id:
        raise ApiError(409, "hotel_different", "Cette réservation concerne un autre établissement.")
    if r["statut"] != "CONFIRMEE":
        raise ApiError(409, "reservation_annulee", "Une réservation annulée ne peut pas faire l'objet d'un avis.")
    if r["date_depart"] > date.today():
        raise ApiError(409, "sejour_non_termine", "Vous pourrez publier un avis après votre départ.")
    # 2) MongoDB : l'index unique sur code_reservation garantit un avis par séjour.
    doc = {
        "hotel_id": hotel_id,
        "code_reservation": code.strip().upper(),
        "auteur": {"prenom": r["nom_client"].split()[0]},
        "note_globale": note,
        "criteres": criteres,
        "titre": titre.strip(),
        "commentaire": commentaire.strip(),
        "type_voyageur": type_voyageur,
        "date_sejour": datetime.combine(r["date_arrivee"], datetime.min.time(), tzinfo=timezone.utc),
        "cree_le": datetime.now(timezone.utc),
    }
    try:
        db.avis().insert_one(doc)
    except DuplicateKeyError:
        raise ApiError(409, "avis_deja_publie", "Un avis a déjà été publié pour ce séjour.")
    # 3) Cache de la note : en cas d'échec, scripts/reconcile.py le recalcule.
    try:
        recalculer_note(hotel_id)
    except Exception:
        log.exception("Recalcul de la note impossible pour l'hôtel %s", hotel_id)
    return {"id": str(doc["_id"]), "note": note}

"""Taux d'occupation (PostgreSQL) enrichi par les villes des fiches (MongoDB)."""
from collections import defaultdict
from datetime import date

from .. import db
from ..errors import ApiError
from ..util import normaliser


def _ids_hotels(ville=None, hotel_id=None):
    filtre = {"statut": "ACTIF"}
    if hotel_id is not None:
        filtre["_id"] = hotel_id
    if ville:
        filtre["ville_norm"] = normaliser(ville)
    return {d["_id"]: d for d in db.hotels().find(filtre, {"nom": 1, "ville": 1, "etoiles": 1})}


def _verifier(du: date, au: date):
    if au <= du:
        raise ApiError(422, "periode_invalide", "La fin de période doit être après le début.")
    if (au - du).days > 800:
        raise ApiError(422, "periode_trop_longue", "La période est limitée à 800 jours.")


def occupation(du: date, au: date, ville=None, hotel_id=None):
    _verifier(du, au)
    fiches = _ids_hotels(ville, hotel_id)
    with db.pg() as conn:
        lignes = conn.execute("SELECT * FROM taux_occupation(%s, %s)", (du, au)).fetchall()
    lignes = [l for l in lignes if l["hotel_id"] in fiches]

    par_ville = defaultdict(lambda: {"chambres": 0, "dispo": 0, "occ": 0, "hotels": 0})
    for l in lignes:
        v = par_ville[fiches[l["hotel_id"]]["ville"]]
        v["chambres"] += l["nb_chambres"]; v["dispo"] += l["nuits_disponibles"]
        v["occ"] += l["nuits_occupees"]; v["hotels"] += 1
    villes = sorted(
        ({"ville": k, "hotels": v["hotels"], "chambres": v["chambres"], "nuits_occupees": v["occ"],
          "nuits_disponibles": v["dispo"], "taux": round(100 * v["occ"] / v["dispo"], 2) if v["dispo"] else 0.0}
         for k, v in par_ville.items()), key=lambda x: -x["taux"])
    dispo = sum(l["nuits_disponibles"] for l in lignes)
    occ = sum(l["nuits_occupees"] for l in lignes)
    hotels = sorted(
        ({"id": l["hotel_id"], "nom": fiches[l["hotel_id"]]["nom"], "ville": fiches[l["hotel_id"]]["ville"],
          "chambres": l["nb_chambres"], "nuits_occupees": l["nuits_occupees"],
          "nuits_disponibles": l["nuits_disponibles"], "taux": float(l["taux"])} for l in lignes),
        key=lambda x: -x["taux"])
    return {
        "du": du.isoformat(), "au": au.isoformat(), "nuits": (au - du).days,
        "global": {"hotels": len(lignes), "nuits_occupees": occ, "nuits_disponibles": dispo,
                   "taux": round(100 * occ / dispo, 2) if dispo else 0.0},
        "par_ville": villes,
        "par_hotel": hotels[:200],
    }


_SQL_MENSUEL = """
WITH mois AS (
    SELECT greatest(m::date, %(du)s::date) AS debut,
           least((m + interval '1 month')::date, %(au)s::date) AS fin
    FROM generate_series(date_trunc('month', %(du)s::date), date_trunc('month', %(au)s::date - 1), interval '1 month') AS m
),
parc AS (SELECT count(*) AS nb FROM chambre WHERE hotel_id = ANY(%(ids)s::int[]))
SELECT mois.debut, mois.fin,
       parc.nb * (mois.fin - mois.debut) AS nuits_disponibles,
       coalesce((
           SELECT sum(upper(r.periode * daterange(mois.debut, mois.fin)) - lower(r.periode * daterange(mois.debut, mois.fin)))
           FROM reservation r JOIN chambre c ON c.chambre_id = r.chambre_id
           WHERE c.hotel_id = ANY(%(ids)s::int[]) AND r.statut = 'CONFIRMEE'
             AND r.periode && daterange(mois.debut, mois.fin)), 0) AS nuits_occupees
FROM mois CROSS JOIN parc
ORDER BY mois.debut
"""


def occupation_mensuelle(du: date, au: date, ville=None, hotel_id=None):
    _verifier(du, au)
    ids = list(_ids_hotels(ville, hotel_id).keys())
    with db.pg() as conn:
        rows = conn.execute(_SQL_MENSUEL, {"du": du, "au": au, "ids": ids}).fetchall()
    return [{"mois": r["debut"].strftime("%Y-%m"), "nuits_occupees": int(r["nuits_occupees"]),
             "nuits_disponibles": int(r["nuits_disponibles"]),
             "taux": round(100 * int(r["nuits_occupees"]) / int(r["nuits_disponibles"]), 2) if r["nuits_disponibles"] else 0.0}
            for r in rows]

"""Réservation transactionnelle : tout ou rien, sans conflit de dates."""
import logging
import secrets
from datetime import date

from psycopg import errors

from .. import config, db
from ..catalogue import LIBELLE_CATEGORIE
from ..errors import ApiError
from ..util import num, valider_sejour
from . import hotels

log = logging.getLogger("reservations")
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _code():
    return "RSV-" + "".join(secrets.choice(ALPHABET) for _ in range(8))


def creer(chambre_id, arrivee, depart, voyageurs, nom, email, mode, simuler_echec_paiement=False):
    nuits = valider_sejour(arrivee, depart)
    try:
        with db.pg() as conn:  # une transaction : commit en sortie, rollback sur exception
            chambre = conn.execute(
                """SELECT c.chambre_id, c.hotel_id, c.numero, c.categorie, c.capacite, h.statut
                   FROM chambre c JOIN hotel h ON h.hotel_id = c.hotel_id
                   WHERE c.chambre_id = %s""", (chambre_id,)).fetchone()
            if not chambre or chambre["statut"] != "ACTIF":
                raise ApiError(404, "chambre_introuvable", "Cette chambre n'existe pas ou n'est plus proposée.")
            if voyageurs > chambre["capacite"]:
                raise ApiError(422, "capacite_depassee", f"Cette chambre accueille {chambre['capacite']} voyageur(s) au maximum.")

            prix = conn.execute(
                """SELECT sum(t.prix_nuit) AS total, count(*) AS couvertes
                   FROM generate_series(0, %s - 1) AS g(i)
                   JOIN tarif_periode t ON t.chambre_id = %s AND t.periode @> (%s::date + g.i)""",
                (nuits, chambre_id, arrivee)).fetchone()
            if prix["couvertes"] != nuits:
                raise ApiError(422, "tarif_indisponible", "Aucun tarif n'est défini pour toutes les nuits demandées.")
            total = prix["total"]

            # La contrainte d'exclusion tranche les accès concurrents : le second insert échoue.
            for _ in range(5):
                code = _code()
                try:
                    with conn.transaction():  # point de sauvegarde : collision de code seulement
                        res = conn.execute(
                            """INSERT INTO reservation (code, chambre_id, date_arrivee, date_depart,
                                   nb_voyageurs, nom_client, email_client, montant_total)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                               RETURNING reservation_id, cree_le""",
                            (code, chambre_id, arrivee, depart, voyageurs, nom.strip(), email.strip(), total)).fetchone()
                    break
                except errors.UniqueViolation as e:
                    if "code" not in str(e):
                        raise
            else:
                raise ApiError(500, "code_indisponible", "Impossible de générer un code de réservation.")

            if simuler_echec_paiement and config.ENABLE_TEST_FLAGS:
                raise ApiError(402, "paiement_refuse", "Le paiement a été refusé : aucune réservation n'a été créée.")
            conn.execute(
                "INSERT INTO paiement (reservation_id, montant, mode, statut) VALUES (%s, %s, %s, 'PAYE')",
                (res["reservation_id"], total, mode))
    except errors.ExclusionViolation:
        raise ApiError(409, "chambre_indisponible",
                       "Cette chambre vient d'être réservée sur ces dates. Choisissez une autre chambre ou d'autres dates.")
    hotel = hotels.resume(chambre["hotel_id"])
    return {
        "code": code,
        "statut": "CONFIRMEE",
        "hotel": hotel,
        "chambre": {"numero": chambre["numero"], "categorie": LIBELLE_CATEGORIE[chambre["categorie"]]},
        "arrivee": arrivee.isoformat(),
        "depart": depart.isoformat(),
        "nuits": nuits,
        "voyageurs": voyageurs,
        "montant_total": num(total),
        "paiement": {"mode": mode, "statut": "PAYE"},
    }


_SQL_DETAIL = """
SELECT r.reservation_id, r.code, r.date_arrivee, r.date_depart, r.nb_voyageurs, r.nom_client,
       r.email_client, r.statut, r.montant_total, c.numero, c.categorie, c.hotel_id,
       p.mode, p.statut AS statut_paiement
FROM reservation r
JOIN chambre c ON c.chambre_id = r.chambre_id
LEFT JOIN paiement p ON p.reservation_id = r.reservation_id
WHERE r.code = %s AND lower(r.email_client) = lower(%s)
"""


def _vue(r):
    return {
        "code": r["code"],
        "statut": r["statut"],
        "hotel": hotels.resume(r["hotel_id"]),
        "chambre": {"numero": r["numero"], "categorie": LIBELLE_CATEGORIE[r["categorie"]]},
        "arrivee": r["date_arrivee"].isoformat(),
        "depart": r["date_depart"].isoformat(),
        "nuits": (r["date_depart"] - r["date_arrivee"]).days,
        "voyageurs": r["nb_voyageurs"],
        "client": r["nom_client"],
        "montant_total": num(r["montant_total"]),
        "paiement": {"mode": r["mode"], "statut": r["statut_paiement"]},
        "annulable": r["statut"] == "CONFIRMEE" and r["date_arrivee"] > date.today(),
        "avis_possible": r["statut"] == "CONFIRMEE" and r["date_depart"] <= date.today(),
    }


def consulter(code, email):
    with db.pg() as conn:
        r = conn.execute(_SQL_DETAIL, (code.strip().upper(), email.strip())).fetchone()
    if not r:
        raise ApiError(404, "reservation_introuvable", "Aucune réservation ne correspond à ce code et cet e-mail.")
    return _vue(r)


def annuler(code, email):
    with db.pg() as conn:
        r = conn.execute(_SQL_DETAIL + " FOR UPDATE OF r", (code.strip().upper(), email.strip())).fetchone()
        if not r:
            raise ApiError(404, "reservation_introuvable", "Aucune réservation ne correspond à ce code et cet e-mail.")
        if r["statut"] == "ANNULEE":
            raise ApiError(409, "deja_annulee", "Cette réservation est déjà annulée.")
        if r["date_arrivee"] <= date.today():
            raise ApiError(409, "annulation_impossible", "Le séjour a déjà commencé : l'annulation n'est plus possible.")
        conn.execute("UPDATE reservation SET statut = 'ANNULEE' WHERE reservation_id = %s", (r["reservation_id"],))
        conn.execute("UPDATE paiement SET statut = 'REMBOURSE' WHERE reservation_id = %s", (r["reservation_id"],))
        r = conn.execute(_SQL_DETAIL, (code.strip().upper(), email.strip())).fetchone()
    return _vue(r)

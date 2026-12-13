"""Recherche de chambres libres : requête SQL centrale de la plateforme."""
from datetime import date

from .. import db
from ..util import num

# Une chambre est libre si aucune réservation CONFIRMEE ne chevauche [arr, dep[.
# Le prix est la somme des tarifs des nuits ; toutes les nuits doivent être tarifées.
_BASE = """
WITH candidates AS (
    SELECT c.chambre_id, c.hotel_id, c.numero, c.categorie, c.capacite
    FROM chambre c
    JOIN hotel h ON h.hotel_id = c.hotel_id
    WHERE h.statut = 'ACTIF'
      AND c.hotel_id = ANY(%(hotels)s::int[])
      AND c.capacite >= %(voy)s
      AND NOT EXISTS (
            SELECT 1 FROM reservation r
            WHERE r.chambre_id = c.chambre_id
              AND r.statut = 'CONFIRMEE'
              AND r.periode && daterange(%(arr)s::date, %(dep)s::date, '[)'))
),
tarifees AS (
    SELECT cd.*, p.total, p.couvertes
    FROM candidates cd
    CROSS JOIN LATERAL (
        SELECT sum(t.prix_nuit) AS total, count(*) AS couvertes
        FROM generate_series(0, %(n)s - 1) AS g(i)
        JOIN tarif_periode t
          ON t.chambre_id = cd.chambre_id
         AND t.periode @> (%(arr)s::date + g.i)
    ) p
),
libres AS (
    SELECT *, round(total / %(n)s, 2) AS prix_nuit
    FROM tarifees
    WHERE couvertes = %(n)s
      AND (%(pmin)s::numeric IS NULL OR total / %(n)s >= %(pmin)s::numeric)
      AND (%(pmax)s::numeric IS NULL OR total / %(n)s <= %(pmax)s::numeric)
)
"""

SQL_UNE_PAR_HOTEL = _BASE + """
SELECT DISTINCT ON (hotel_id)
       hotel_id, chambre_id, numero, categorie, capacite, total, prix_nuit,
       count(*) OVER (PARTITION BY hotel_id) AS nb_libres
FROM libres
ORDER BY hotel_id, total, chambre_id
"""

SQL_TOUTES = _BASE + """
SELECT hotel_id, chambre_id, numero, categorie, capacite, total, prix_nuit
FROM libres
ORDER BY total, chambre_id
"""

SQL_A_PARTIR_DE = """
SELECT c.hotel_id, min(t.prix_nuit) AS prix_nuit
FROM tarif_periode t
JOIN chambre c ON c.chambre_id = t.chambre_id
JOIN hotel h ON h.hotel_id = c.hotel_id
WHERE h.statut = 'ACTIF'
  AND c.hotel_id = ANY(%(hotels)s::int[])
  AND t.periode @> current_date
GROUP BY c.hotel_id
"""


def _params(hotel_ids, arrivee: date, depart: date, voyageurs, pmin, pmax):
    return {
        "hotels": list(hotel_ids),
        "arr": arrivee,
        "dep": depart,
        "n": (depart - arrivee).days,
        "voy": voyageurs or 1,
        "pmin": pmin,
        "pmax": pmax,
    }


def une_chambre_par_hotel(hotel_ids, arrivee, depart, voyageurs=1, pmin=None, pmax=None):
    """Chambre libre la moins chère de chaque hôtel + nombre de chambres libres."""
    if not hotel_ids:
        return {}
    with db.pg() as conn:
        rows = conn.execute(SQL_UNE_PAR_HOTEL, _params(hotel_ids, arrivee, depart, voyageurs, pmin, pmax)).fetchall()
    return {r["hotel_id"]: {k: num(v) for k, v in r.items()} for r in rows}


def chambres_libres(hotel_id, arrivee, depart, voyageurs=1, pmin=None, pmax=None):
    with db.pg() as conn:
        rows = conn.execute(SQL_TOUTES, _params([hotel_id], arrivee, depart, voyageurs, pmin, pmax)).fetchall()
    return [{k: num(v) for k, v in r.items()} for r in rows]


def prix_a_partir_de(hotel_ids):
    if not hotel_ids:
        return {}
    with db.pg() as conn:
        rows = conn.execute(SQL_A_PARTIR_DE, {"hotels": list(hotel_ids)}).fetchall()
    return {r["hotel_id"]: num(r["prix_nuit"]) for r in rows}

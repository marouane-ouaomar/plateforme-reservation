#!/usr/bin/env python3
"""Mesures de performance (médiane sur N exécutions) : SQL, MongoDB, réservation."""
import json
import statistics
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db  # noqa: E402
from app.services import avis, disponibilites, hotels, stats  # noqa: E402


def mesurer(nom, fn, n=30):
    fn()
    t = []
    for _ in range(n):
        d = time.perf_counter(); fn(); t.append((time.perf_counter() - d) * 1000)
    t.sort()
    return {"mesure": nom, "mediane_ms": round(statistics.median(t), 2), "p95_ms": round(t[int(n * .95) - 1], 2), "n": n}


def main():
    res = []
    arr, dep = date(2027, 3, 10), date(2027, 3, 13)
    tous = [d["_id"] for d in db.hotels().find({}, {"_id": 1})]
    marrakech = [d["_id"] for d in db.hotels().find({"ville_norm": "marrakech"}, {"_id": 1})]

    res.append(mesurer("PG : chambres libres, 43 hôtels (Marrakech)", lambda: disponibilites.une_chambre_par_hotel(marrakech, arr, dep, 2)))
    res.append(mesurer("PG : chambres libres, 300 hôtels", lambda: disponibilites.une_chambre_par_hotel(tous, arr, dep, 2)))
    res.append(mesurer("PG : chambres libres d'un hôtel", lambda: disponibilites.chambres_libres(marrakech[0], arr, dep, 2)))
    res.append(mesurer("Recherche complète (Mongo + PG), Marrakech", lambda: hotels.rechercher("Marrakech", arr, dep, 2, None, 1500, 3.5, [], "pertinence", 1)))

    sql = "SELECT count(*) FROM chambre c WHERE c.hotel_id = ANY(%s) AND NOT EXISTS (SELECT 1 FROM reservation r WHERE r.chambre_id=c.chambre_id AND r.statut='CONFIRMEE' AND r.periode && daterange(%s,%s,'[)'))"
    def sans_index():
        with db.pg() as c:
            c.execute("SET LOCAL enable_indexscan = off; SET LOCAL enable_bitmapscan = off; SET LOCAL enable_indexonlyscan = off")
            c.execute(sql, ([marrakech[0]], arr, dep)).fetchone()
    def avec_index():
        with db.pg() as c:
            c.execute(sql, ([marrakech[0]], arr, dep)).fetchone()
    res.append(mesurer("PG : anti-jointure chevauchement, AVEC index gist (1 hôtel)", avec_index))
    res.append(mesurer("PG : anti-jointure chevauchement, SANS index (1 hôtel)", sans_index))

    res.append(mesurer("PG : taux d'occupation, 1 mois, 300 hôtels", lambda: stats.occupation(date(2026, 8, 1), date(2026, 9, 1))))
    res.append(mesurer("PG : taux d'occupation, 12 mois (mensuel)", lambda: stats.occupation_mensuelle(date(2026, 7, 1), date(2027, 7, 1))))
    res.append(mesurer("Mongo : synthèse d'avis d'un hôtel ($facet)", lambda: avis.synthese(5)))
    res.append(mesurer("Mongo : classement bayésien d'une ville ($lookup, $setWindowFields)", lambda: avis.classement_hotels("Rabat")))
    res.append(mesurer("Mongo : classement des villes", avis.classement_villes))
    res.append(mesurer("Mongo : hôtels proches ($geoNear, 10 km)", lambda: hotels.proches(31.63, -7.98, 10, 12)))

    def explain(hint=None):
        cmd = {"find": "hotels", "filter": {"ville_norm": "marrakech", "note_moyenne": {"$gte": 4}}}
        if hint:
            cmd["hint"] = hint
        return db.mdb().command({"explain": cmd, "verbosity": "executionStats"})["executionStats"]
    plan_idx = explain()
    plan_scan = explain({"$natural": 1})
    res.append({"mesure": "Mongo : filtre ville + note, AVEC index (documents examinés)", "documents_examines": plan_idx["totalDocsExamined"], "ms": plan_idx["executionTimeMillis"]})
    res.append({"mesure": "Mongo : filtre ville + note, SANS index (documents examinés)", "documents_examines": plan_scan["totalDocsExamined"], "ms": plan_scan["executionTimeMillis"]})

    with db.pg() as c:
        res.append({"mesure": "Taille des tables", "detail": {r["relation"]: r["taille"] for r in c.execute(
            """SELECT relname AS relation, pg_size_pretty(pg_total_relation_size(oid)) AS taille FROM pg_class
               WHERE relname IN ('hotel','chambre','tarif_periode','reservation','paiement') ORDER BY relname""")}})
    for r in res:
        print(json.dumps(r, ensure_ascii=False))
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

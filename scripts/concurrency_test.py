#!/usr/bin/env python3
"""Tests d'accès concurrents sur la réservation.

A. N clients réservent la MÊME chambre sur les MÊMES dates simultanément -> 1 succès attendu.
B. Rafale de demandes sur des intervalles différents qui se chevauchent -> aucun chevauchement final.
C. Échec de paiement simulé -> aucune ligne de réservation (atomicité).
D. Contre-exemple : vérifier-puis-insérer SANS contrainte d'exclusion -> doubles réservations.

Usage : python scripts/concurrency_test.py [--base-url http://localhost:8000] [--threads 50]
"""
import argparse
import json
import os
import random
import statistics
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import httpx
import psycopg

DSN = os.getenv("POSTGRES_DSN", "postgresql://postgres:2003@localhost:5432/booking")


def trouver_chambre_libre(client, debut: date, fin: date):
    for hotel_id in random.sample(range(1, 301), 40):
        r = client.get(f"/api/hotels/{hotel_id}/chambres", params={"du": debut, "au": fin, "voyageurs": 1})
        if r.status_code == 200 and r.json()["chambres"]:
            return r.json()["chambres"][0]["chambre_id"]
    raise SystemExit("Aucune chambre libre trouvée (jeu de données chargé ?)")


def corps(chambre_id, arr, dep, i, **extra):
    return {"chambre_id": chambre_id, "arrivee": str(arr), "depart": str(dep), "voyageurs": 1,
            "nom": f"Testeur {i}", "email": f"testeur{i}@test.local", "mode_paiement": "CARTE", **extra}


def rafale(base, requetes, threads):
    """Envoie les requêtes avec un maximum de simultanéité ; renvoie [(statut, durée_ms)]."""
    barriere = threading.Barrier(min(threads, len(requetes)))
    resultats = []

    def travail(args):
        i, payload = args
        with httpx.Client(base_url=base, timeout=60) as c:
            if i < barriere.parties:
                barriere.wait()
            t = time.perf_counter()
            r = c.post("/api/reservations", json=payload)
            return r.status_code, (time.perf_counter() - t) * 1000

    with ThreadPoolExecutor(max_workers=threads) as ex:
        resultats = list(ex.map(travail, enumerate(requetes)))
    return resultats


def stats_latence(res):
    d = sorted(x[1] for x in res)
    return {"p50_ms": round(statistics.median(d), 1), "p95_ms": round(d[int(len(d) * .95) - 1], 1), "max_ms": round(d[-1], 1)}


def scenario_a(base, threads, conn):
    with httpx.Client(base_url=base, timeout=30) as c:
        arr = date(2027, 9, 1) + timedelta(days=random.randint(0, 60)); dep = arr + timedelta(days=3)
        chambre = trouver_chambre_libre(c, arr, dep)
    res = rafale(base, [corps(chambre, arr, dep, i) for i in range(threads)], threads)
    c = Counter(s for s, _ in res)
    en_base = conn.execute("SELECT count(*) FROM reservation WHERE chambre_id=%s AND date_arrivee=%s AND statut='CONFIRMEE'", (chambre, arr)).fetchone()[0]
    return {"scenario": "A - même chambre, mêmes dates", "requetes": threads, "201": c[201], "409": c[409], "autres": threads - c[201] - c[409],
            "reservations_en_base": en_base, **stats_latence(res), "ok": c[201] == 1 and c[409] == threads - 1 and en_base == 1}


def scenario_b(base, threads, conn, tentatives=150):
    with httpx.Client(base_url=base, timeout=30) as c:
        debut = date(2027, 10, 1) + timedelta(days=random.randint(0, 40)); fin = debut + timedelta(days=20)
        chambre = trouver_chambre_libre(c, debut, fin)
    reqs = []
    for i in range(tentatives):
        arr = debut + timedelta(days=random.randint(0, 18)); dep = min(fin, arr + timedelta(days=random.randint(1, 4)))
        reqs.append(corps(chambre, arr, dep, 1000 + i))
    res = rafale(base, reqs, threads)
    c = Counter(s for s, _ in res)
    chevauchements = conn.execute(
        """SELECT count(*) FROM reservation a JOIN reservation b
           ON a.chambre_id = b.chambre_id AND a.reservation_id < b.reservation_id AND a.periode && b.periode
           WHERE a.chambre_id = %s AND a.statut='CONFIRMEE' AND b.statut='CONFIRMEE'""", (chambre,)).fetchone()[0]
    nuits = conn.execute("SELECT coalesce(sum(date_depart-date_arrivee),0) FROM reservation WHERE chambre_id=%s AND date_arrivee>=%s AND statut='CONFIRMEE'", (chambre, debut)).fetchone()[0]
    return {"scenario": "B - intervalles chevauchants", "requetes": tentatives, "201": c[201], "409": c[409], "autres": tentatives - c[201] - c[409],
            "chevauchements_en_base": chevauchements, "nuits_vendues": int(nuits), **stats_latence(res),
            "ok": chevauchements == 0 and c[201] + c[409] == tentatives}


def scenario_c(base, conn):
    with httpx.Client(base_url=base, timeout=30) as c:
        arr = date(2027, 11, 1) + timedelta(days=random.randint(0, 40)); dep = arr + timedelta(days=2)
        chambre = trouver_chambre_libre(c, arr, dep)
        r1 = c.post("/api/reservations", json=corps(chambre, arr, dep, 5000, simuler_echec_paiement=True))
        lignes = conn.execute("SELECT count(*) FROM reservation WHERE chambre_id=%s AND date_arrivee=%s", (chambre, arr)).fetchone()[0]
        r2 = c.post("/api/reservations", json=corps(chambre, arr, dep, 5001))
    return {"scenario": "C - échec de paiement (atomicité)", "statut_echec": r1.status_code, "lignes_apres_echec": lignes,
            "reservation_suivante": r2.status_code, "ok": r1.status_code == 402 and lignes == 0 and r2.status_code == 201}


def scenario_d(threads):
    """Vérifier-puis-insérer sans contrainte : la course produit des doubles réservations."""
    threads = min(threads, 40)  # une connexion PostgreSQL par thread : reste sous max_connections
    with psycopg.connect(DSN, autocommit=True) as c:
        c.execute("DROP TABLE IF EXISTS essai_naif; CREATE TABLE essai_naif (chambre_id int, arrivee date, depart date)")
    barriere = threading.Barrier(threads, timeout=30)
    arr, dep = date(2027, 9, 1), date(2027, 9, 4)

    def travail(_):
        with psycopg.connect(DSN) as c:
            barriere.wait()
            libre = c.execute("SELECT count(*) FROM essai_naif WHERE chambre_id=1 AND arrivee < %s AND depart > %s", (dep, arr)).fetchone()[0] == 0
            if libre:
                time.sleep(0.01)  # latence applicative réaliste entre le contrôle et l'écriture
                c.execute("INSERT INTO essai_naif VALUES (1, %s, %s)", (arr, dep))
                return 1
            return 0

    with ThreadPoolExecutor(max_workers=threads) as ex:
        succes = sum(ex.map(travail, range(threads)))
    with psycopg.connect(DSN, autocommit=True) as c:
        c.execute("DROP TABLE essai_naif")
    return {"scenario": "D - sans contrainte (contre-exemple)", "requetes": threads, "reservations_acceptees": succes, "ok": succes > 1}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8000")
    ap.add_argument("--threads", type=int, default=50)
    ap.add_argument("--json", help="écrit les résultats dans ce fichier")
    ap.add_argument("--keep", action="store_true", help="ne supprime pas les réservations de test")
    a = ap.parse_args()
    random.seed()
    with psycopg.connect(DSN, autocommit=True) as conn:
        resultats = [scenario_a(a.base_url, a.threads, conn), scenario_b(a.base_url, a.threads, conn),
                     scenario_c(a.base_url, conn), scenario_d(a.threads)]
        if not a.keep:
            conn.execute("DELETE FROM reservation WHERE email_client LIKE '%@test.local'")
    for r in resultats:
        print(("OK   " if r["ok"] else "ECHEC"), json.dumps(r, ensure_ascii=False))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(resultats, f, ensure_ascii=False, indent=2)
    sys.exit(0 if all(r["ok"] for r in resultats[:3]) else 1)


if __name__ == "__main__":
    main()

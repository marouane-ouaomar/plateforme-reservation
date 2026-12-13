#!/usr/bin/env python3
"""Générateur de données réalistes : 300 hôtels, chambres, tarifs, 50 000 réservations, avis.

Usage : python scripts/seed.py --reset [--hotels 300] [--reservations 50000] [--seed 42]
Les réservations générées ne se chevauchent jamais (par chambre) : la contrainte
d'exclusion de PostgreSQL valide le jeu de données pendant le chargement.
"""
import argparse
import bisect
import math
import random
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402
from pymongo import UpdateOne  # noqa: E402

from app import bootstrap, config, db, media  # noqa: E402
from app.catalogue import CATEGORIES_CHAMBRE, EQUIPEMENTS, TYPES_VOYAGEUR, VILLES  # noqa: E402
from app.util import normaliser  # noqa: E402

FEMININS = ["Yasmine", "Layla", "Amina", "Zahra", "Salma", "Nour", "Malika", "Soraya", "Lalla Mina", "Meriem", "Ghita", "Kenza", "Imane", "Souad", "Hafsa"]
MOTS = ["Andalous", "Atlas", "Médina", "Oasis", "Jasmin", "Safran", "Azur", "Palmier", "Horizon", "Sahara", "Zitoun", "Amandier", "Cèdre", "Majorelle", "Aurore", "Étoile", "Lumière", "Alhambra", "Almoravides", "Mérinides", "Saadiens", "Menara", "Chems", "Bahia", "Koutoubia", "Orient"]
MOTS_COTE = ["Océan", "Plage", "Corniche", "Marina", "Dunes", "Vagues", "Atlantique"]
RUES = ["Mohammed V", "Hassan II", "Zerktouni", "des Almohades", "de la Liberté", "Moulay Youssef", "Ibn Batouta", "des Orangers", "du Palmier", "de la Kasbah", "El Jadida", "des Remparts"]
PRENOMS = ["Mohamed", "Fatima", "Youssef", "Khadija", "Omar", "Salma", "Hamza", "Imane", "Anas", "Sara", "Karim", "Nadia", "Ayoub", "Meryem", "Yassine", "Hajar", "Mehdi", "Zineb", "Amine", "Lina", "Thomas", "Camille", "Lucas", "Emma", "Hugo", "Sofia", "Daniel", "Laura", "Nicolas", "Julie"]
NOMS = ["El Idrissi", "Benjelloun", "Alaoui", "Tazi", "Bennani", "Cherkaoui", "Lahlou", "Berrada", "Fassi", "Amrani", "Martin", "Bernard", "Dubois", "Garcia", "Rossi", "Müller", "Smith", "Lefèvre", "Chraibi", "Ouazzani"]
DOMAINES = ["gmail.com", "hotmail.fr", "outlook.com", "yahoo.fr", "menara.ma"]
PAYS = ["Maroc", "France", "Espagne", "Belgique", "Allemagne", "Royaume-Uni", "Pays-Bas", "Italie", "Canada", "États-Unis"]
PAYS_POIDS = [30, 30, 8, 6, 6, 6, 4, 4, 3, 3]
ATLANTIQUE = {"Casablanca", "Rabat", "Agadir", "Essaouira", "El Jadida", "Asilah", "Dakhla", "Tanger"}

# Équipements : probabilité par étoiles (1..5), triés par importance d'affichage.
PROBA = {
    "piscine": [.05, .15, .4, .7, .9], "spa": [0, .05, .2, .5, .85], "petit_dejeuner": [.7, .8, .85, .9, .95],
    "wifi": [.9, .95, 1, 1, 1], "parking": [.5, .55, .6, .65, .7], "clim": [.4, .6, .9, 1, 1],
    "restaurant": [.2, .3, .5, .8, .95], "terrasse": [.5, .55, .6, .6, .6], "navette": [0, .05, .15, .5, .8],
    "salle_sport": [0, .02, .2, .6, .9], "bar": [.1, .15, .25, .6, .8], "reception_24h": [.3, .4, .7, .85, 1],
    "chauffage": [.4, .5, .5, .6, .8], "animaux": [.2, .2, .2, .15, .1], "accessible": [.1, .2, .4, .6, .8],
}
BASE_PRIX = {1: 280, 2: 380, 3: 560, 4: 950, 5: 1800}
FACTEUR_TYPE = {"Riad": 1.1, "Maison d'hôtes": 0.95, "Auberge": 0.85, "Résidence": 0.9, "Hôtel": 1.0}
FACTEUR_VILLE = {"Marrakech": 1.2, "Dakhla": 1.1, "Casablanca": 1.0, "Agadir": 1.0, "Rabat": 1.0, "Essaouira": 1.0, "Merzouga": 1.0,
                 "Tanger": .95, "Ifrane": .95, "Fès": .9, "Asilah": .9, "Saïdia": .9, "Chefchaouen": .85, "Ouarzazate": .85,
                 "El Jadida": .85, "Al Hoceïma": .85, "Meknès": .8, "Tétouan": .8, "Oujda": .75}
MULT_CATEGORIE = {"SIMPLE": .75, "DOUBLE": 1.0, "TWIN": 1.0, "FAMILIALE": 1.4, "SUITE": 1.9}
SAISONS = [  # début, fin (exclue), libellé, clé
    (date(2026, 1, 1), date(2026, 1, 6), "Fêtes", "fetes"), (date(2026, 1, 6), date(2026, 3, 1), "Basse saison", "basse"),
    (date(2026, 3, 1), date(2026, 6, 1), "Printemps", "haute"), (date(2026, 6, 1), date(2026, 9, 1), "Été", "ete"),
    (date(2026, 9, 1), date(2026, 12, 20), "Automne", "automne"), (date(2026, 12, 20), date(2027, 1, 6), "Fêtes", "fetes"),
    (date(2027, 1, 6), date(2027, 3, 1), "Basse saison", "basse"), (date(2027, 3, 1), date(2027, 6, 1), "Printemps", "haute"),
    (date(2027, 6, 1), date(2027, 9, 1), "Été", "ete"), (date(2027, 9, 1), date(2027, 12, 20), "Automne", "automne"),
    (date(2027, 12, 20), date(2028, 1, 1), "Fêtes", "fetes"),
]
MULT_SAISON = {"basse": .85, "haute": 1.15, "ete": 1.0, "automne": 1.1, "fetes": 1.4}
FENETRE = (date(2026, 7, 1), date(2027, 6, 30))
DEMANDE_MOIS = {1: .45, 2: .5, 3: .8, 4: .9, 5: .8, 6: .65, 7: .75, 8: .9, 9: .85, 10: .95, 11: .8, 12: .85}

TITRES = {5: ["Séjour parfait", "Une adresse à recommander", "Au-delà de nos attentes", "Coup de cœur", "Un vrai moment de détente"],
          4: ["Très bon séjour", "Belle adresse", "Excellent rapport qualité-prix", "Agréable et bien situé"],
          3: ["Correct sans plus", "Séjour mitigé", "Bien mais perfectible"], 2: ["Déçu par le séjour", "Peut mieux faire"], 1: ["À éviter", "Très décevant"]}
POS = ["Le personnel a été aimable et attentionné du début à la fin.", "L'accueil à l'arrivée était chaleureux et efficace.",
       "La chambre était impeccable et très bien entretenue.", "L'emplacement est idéal pour découvrir {ville}.",
       "Le petit-déjeuner était copieux, avec des produits frais.", "La literie est très confortable, nous avons très bien dormi.",
       "Les espaces communs sont soignés et calmes.", "Le rapport qualité-prix est excellent pour {ville}."]
MIX = ["La chambre était propre mais un peu bruyante le soir.", "Le service est correct, avec une attente un peu longue à la réception.",
       "Bon emplacement, mais la salle de bain mériterait d'être rénovée.", "Le petit-déjeuner est correct sans être mémorable."]
NEG = ["La chambre ne correspondait pas tout à fait aux photos.", "Beaucoup de bruit et un service peu réactif.",
       "La propreté était insuffisante à notre arrivée.", "Le rapport qualité-prix n'est pas au rendez-vous."]
FIN_POS = ["Nous reviendrons avec plaisir.", "Je recommande vivement.", "Une très belle étape à {ville}."]
FIN_NEG = ["Je ne recommande pas.", "Nous espérions mieux."]


def sans_accents(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn").replace(" ", "").replace("'", "")


def choisir(r, options, poids):
    return r.choices(options, weights=poids, k=1)[0]


def generer_hotels(r, n):
    poids = [v[3] for v in VILLES]
    total = sum(poids)
    quotas = [max(2, round(n * p / total)) for p in poids]
    while sum(quotas) != n:
        i = quotas.index(max(quotas)) if sum(quotas) > n else quotas.index(min(quotas))
        quotas[i] += -1 if sum(quotas) > n else 1
    hotels, noms_pris, hid = [], set(), 0
    for (ville, lat, lng, _, cotier, medina), q in zip(VILLES, quotas):
        for _ in range(q):
            hid += 1
            if ville == "Merzouga":
                typ = choisir(r, ["Auberge", "Hôtel"], [.6, .4])
            elif medina:
                typ = choisir(r, ["Riad", "Maison d'hôtes", "Hôtel", "Résidence"], [.4, .2, .35, .05])
            else:
                typ = choisir(r, ["Hôtel", "Résidence", "Maison d'hôtes", "Auberge"], [.65, .15, .1, .1])
            if typ == "Riad":
                etoiles = choisir(r, [3, 4, 5], [.2, .5, .3]); nb = r.randint(3, 7)
            elif typ in ("Maison d'hôtes", "Auberge"):
                etoiles = choisir(r, [2, 3, 4], [.25, .5, .25]); nb = r.randint(3, 6)
            elif typ == "Résidence":
                etoiles = choisir(r, [2, 3, 4], [.3, .5, .2]); nb = r.randint(5, 9)
            else:
                etoiles = choisir(r, [1, 2, 3, 4, 5], [.05, .15, .3, .3, .2])
                nb = {1: r.randint(5, 8), 2: r.randint(5, 9), 3: r.randint(6, 10), 4: r.randint(8, 14), 5: r.randint(10, 16)}[etoiles]
            for essai in range(30):
                mot = r.choice(MOTS_COTE + MOTS if cotier and r.random() < .35 else MOTS)
                nom = {"Riad": lambda: f"Riad {r.choice(FEMININS + MOTS)}", "Maison d'hôtes": lambda: f"Dar {r.choice(FEMININS + MOTS)}",
                       "Auberge": lambda: r.choice([f"Auberge {mot}", f"Kasbah {mot}"]), "Résidence": lambda: f"Résidence {mot}",
                       "Hôtel": lambda: r.choice([f"Hôtel {mot}", f"Grand Hôtel {mot}", f"{mot} Hôtel & Spa" if etoiles >= 4 else f"Hôtel {mot}", f"{mot} Palace" if etoiles >= 4 else f"Hôtel {mot}"])}[typ]()
                if (nom, ville) not in noms_pris:
                    break
            else:
                nom = f"{nom} {hid}"
            noms_pris.add((nom, ville))
            sigma = 0.004 if typ == "Riad" else (0.03 if r.random() < .1 else 0.012)
            equip = [c for c in PROBA if r.random() < PROBA[c][etoiles - 1] * (1.0 if c != "piscine" or typ != "Riad" else 1.5)]
            if cotier and etoiles >= 3 and r.random() < .35:
                equip.append("plage")
            mer = "l'océan Atlantique" if ville in ATLANTIQUE else "la Méditerranée"
            if typ == "Riad":
                debut = f"Niché dans les ruelles de la médina de {ville}, le {nom} est une maison traditionnelle rénovée autour d'un patio."
            elif cotier and "plage" in equip:
                debut = f"Face à {mer}, le {nom} offre un accès direct à la plage à {ville}."
            elif typ == "Auberge":
                debut = f"Aux portes de {ville}, le {nom} propose un hébergement simple dans un cadre authentique."
            else:
                debut = f"À {r.randint(3, 15)} minutes du centre de {ville}, le {nom} accueille ses hôtes dans {nb} chambres confortables."
            atouts = [EQUIPEMENTS[c][0].lower() for c in equip if c in ("piscine", "spa", "restaurant", "terrasse", "salle_sport")]
            milieu = (" Vous y trouverez : " + ", ".join(atouts[:4]) + ".") if atouts else " Les chambres sont calmes et bien équipées."
            fin = " Le petit-déjeuner est servi chaque matin." if "petit_dejeuner" in equip else " Le personnel vous conseille volontiers pour vos visites."
            k = r.randint(4, 6)
            hotels.append({
                "_id": hid, "nom": nom, "type": typ, "ville": ville, "ville_norm": normaliser(ville), "pays": "Maroc",
                "adresse": f"{r.randint(1, 120)} {r.choice(['rue', 'avenue', 'boulevard', 'derb'])} {r.choice(RUES)}, {ville}",
                "etoiles": etoiles, "description": debut + milieu + fin, "nb_chambres": nb,
                "equipements": [{"code": c, "libelle": EQUIPEMENTS[c][0], "categorie": EQUIPEMENTS[c][1]} for c in equip],
                "photos": [{"url": f"/media/hotels/{hid}/{i}.svg", "legende": media.legende(hid, i), "largeur": 800, "hauteur": 600} for i in range(k)],
                "localisation": {"type": "Point", "coordinates": [round(lng + r.gauss(0, sigma), 6), round(lat + r.gauss(0, sigma), 6)]},
                "note_moyenne": None, "nb_avis": 0, "statut": "ACTIF",
                "contact": {"telephone": f"+212 5{r.randint(22, 39)} {r.randint(10, 99)} {r.randint(10, 99)} {r.randint(10, 99)}"},
                "politique": {"arrivee": "15:00", "depart": "12:00"}, "cree_le": datetime.now(timezone.utc),
                "_cotier": cotier, "_ville_f": FACTEUR_VILLE[ville], "_qualite": min(4.8, max(3.0, r.gauss(3.55 + 0.18 * etoiles, 0.3))),
                "_popularite": r.uniform(.65, 1.0), "_desert": ville in ("Merzouga", "Ouarzazate"),
            })
    return hotels


def generer_chambres(r, hotels):
    chambres = []
    for h in hotels:
        etage_max = 1 if h["nb_chambres"] <= 6 else 3
        for i in range(h["nb_chambres"]):
            poids = [.1, .4, .2, .15, .15] if h["etoiles"] >= 4 else [.15, .4, .25, .15, .05]
            cat = choisir(r, CATEGORIES_CHAMBRE, poids)
            cap = {"SIMPLE": 1, "DOUBLE": 2, "TWIN": 2, "FAMILIALE": r.randint(3, 5), "SUITE": r.randint(2, 4)}[cat]
            etage = 1 + i % etage_max
            chambres.append({"hotel": h, "numero": f"{etage}{i // etage_max + 1:02d}", "categorie": cat, "capacite": cap})
    return chambres


def prix_periodes(r, h, cat):
    base = BASE_PRIX[h["etoiles"]] * FACTEUR_TYPE[h["type"]] * h["_ville_f"] * h["_hf"] * MULT_CATEGORIE[cat]
    out = []
    for debut, fin, libelle, cle in SAISONS:
        m = MULT_SAISON[cle]
        if h["_cotier"] and cle == "ete":
            m = 1.3
        if h["_desert"]:
            m = {"ete": .7, "haute": 1.2, "automne": 1.2}.get(cle, m)
        out.append((debut, fin, libelle, int(round(base * m / 10.0) * 10)))
    return out


def prix_nuit(periodes, jour):
    starts = [p[0] for p in periodes]
    return periodes[bisect.bisect_right(starts, jour) - 1][3]


def candidats(r, chambres, gap_moyen):
    debut, fin = FENETRE
    sorties = []
    for ch in chambres:
        h = ch["hotel"]
        curseur = debut + timedelta(days=r.randint(0, 8))
        while True:
            sejour = choisir(r, [1, 2, 3, 4, 5, 7, 10], [.12, .28, .24, .14, .1, .08, .04])
            depart = curseur + timedelta(days=sejour)
            if depart > fin:
                break
            demande = DEMANDE_MOIS[curseur.month] * h["_popularite"]
            if h["_cotier"] and curseur.month in (7, 8):
                demande = min(1.0, demande * 1.2)
            if r.random() < demande:
                sorties.append((ch, curseur, depart))
            curseur = depart + timedelta(days=int(r.expovariate(1.0 / gap_moyen)))
    return sorties


def faire_nom(r):
    p, n = r.choice(PRENOMS), r.choice(NOMS)
    return f"{p} {n}", f"{sans_accents(p)}.{sans_accents(n)}{r.randint(1, 999)}@{r.choice(DOMAINES)}"


def generer_avis(r, h, resa):
    note_base = h["_qualite"] + r.gauss(0, 0.8)
    note = int(min(5, max(1, round(note_base))))
    crit = {c: int(min(5, max(1, round(note_base + r.gauss(0, 0.6))))) for c in ("proprete", "emplacement", "service", "confort", "rapport_qualite_prix")}
    ville = h["ville"]
    if note >= 4:
        phrases = r.sample(POS, 3) + [r.choice(FIN_POS)]
    elif note == 3:
        phrases = r.sample(MIX, 2) + [r.choice(POS)]
    else:
        phrases = r.sample(NEG, 2) + [r.choice(FIN_NEG)]
    doc = {
        "hotel_id": h["_id"], "code_reservation": resa["code"],
        "auteur": {"prenom": resa["nom"].split()[0], "pays": choisir(r, PAYS, PAYS_POIDS)},
        "note_globale": note, "criteres": crit, "titre": r.choice(TITRES[note]),
        "commentaire": " ".join(phrases).format(ville=ville), "type_voyageur": r.choice(TYPES_VOYAGEUR),
        "date_sejour": datetime.combine(resa["arrivee"], datetime.min.time(), tzinfo=timezone.utc),
        "cree_le": datetime.combine(resa["depart"] + timedelta(days=r.randint(1, 20)), datetime.min.time(), tzinfo=timezone.utc),
    }
    if note >= 4 and r.random() < .25:
        doc["reponse_hotel"] = "Merci pour votre retour, nous serons ravis de vous accueillir à nouveau."
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hotels", type=int, default=300)
    ap.add_argument("--reservations", type=int, default=50000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--reset", action="store_true", help="vide les deux bases avant le chargement")
    a = ap.parse_args()
    r = random.Random(a.seed)
    t0 = time.perf_counter()
    bootstrap.init_all()

    with psycopg.connect(config.POSTGRES_DSN) as conn:
        existant = conn.execute("SELECT count(*) FROM hotel").fetchone()[0]
        if existant and not a.reset:
            sys.exit(f"{existant} hôtels déjà présents : relancez avec --reset pour recharger.")
        if a.reset:
            conn.execute("TRUNCATE hotel, chambre, tarif_periode, reservation, paiement RESTART IDENTITY CASCADE")
            db.hotels().delete_many({}); db.avis().delete_many({})

        hotels = generer_hotels(r, a.hotels)
        for h in hotels:
            h["_hf"] = r.uniform(.88, 1.15)
        chambres = generer_chambres(r, hotels)
        print(f"Hôtels : {len(hotels)} | chambres : {len(chambres)}")

        with conn.cursor() as cur:
            with cur.copy("COPY hotel (hotel_id, statut) FROM STDIN") as cp:
                for h in hotels:
                    cp.write_row((h["_id"], "ACTIF"))
            with cur.copy("COPY chambre (hotel_id, numero, categorie, capacite) FROM STDIN") as cp:
                for c in chambres:
                    cp.write_row((c["hotel"]["_id"], c["numero"], c["categorie"], c["capacite"]))
        ids = {(row[1], row[2]): row[0] for row in conn.execute("SELECT chambre_id, hotel_id, numero FROM chambre")}
        for c in chambres:
            c["id"] = ids[(c["hotel"]["_id"], c["numero"])]
            c["periodes"] = prix_periodes(r, c["hotel"], c["categorie"])
        with conn.cursor() as cur:
            with cur.copy("COPY tarif_periode (chambre_id, periode, prix_nuit, libelle) FROM STDIN") as cp:
                for c in chambres:
                    for d, f, lib, prix in c["periodes"]:
                        cp.write_row((c["id"], f"[{d},{f})", prix, lib))
        print(f"Tarifs par période : {len(chambres) * len(SAISONS)}")

        gap = 5.0
        while True:
            cand = candidats(r, chambres, gap)
            if len(cand) >= a.reservations:
                break
            gap *= 0.85
        cand = r.sample(cand, a.reservations)
        cand.sort(key=lambda x: (x[0]["id"], x[1]))
        codes, lignes, resas = set(), [], []
        alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
        maintenant = datetime.now(timezone.utc)
        for ch, arr, dep in cand:
            while True:
                code = "RSV-" + "".join(r.choice(alphabet) for _ in range(8))
                if code not in codes:
                    codes.add(code); break
            nom, email = faire_nom(r)
            nuits = (dep - arr).days
            total = sum(prix_nuit(ch["periodes"], arr + timedelta(days=i)) for i in range(nuits))
            futur = arr > date.today()
            statut = "ANNULEE" if r.random() < (.14 if futur else .09) else "CONFIRMEE"
            cree = datetime.combine(arr, datetime.min.time(), tzinfo=timezone.utc) - timedelta(days=int(r.expovariate(1 / 25)) + 2, hours=-r.randint(8, 22))
            cree = min(cree, maintenant - timedelta(minutes=r.randint(5, 600)))
            voy = min(ch["capacite"], max(1, int(round(r.gauss(ch["capacite"] * .8, .8)))))
            lignes.append((code, ch["id"], arr, dep, voy, nom, email, statut, total, cree))
            resas.append({"code": code, "hotel": ch["hotel"], "nom": nom, "arrivee": arr, "depart": dep, "statut": statut})
        with conn.cursor() as cur:
            with cur.copy("COPY reservation (code, chambre_id, date_arrivee, date_depart, nb_voyageurs, nom_client, email_client, statut, montant_total, cree_le) FROM STDIN") as cp:
                for l in lignes:
                    cp.write_row(l)
        conn.execute("""INSERT INTO paiement (reservation_id, montant, mode, statut, paye_le)
                        SELECT reservation_id, montant_total,
                               (ARRAY['CARTE','CARTE','CARTE','VIREMENT','ESPECES'])[1 + floor(random() * 5)::int],
                               CASE WHEN statut = 'ANNULEE' THEN 'REMBOURSE' ELSE 'PAYE' END, cree_le
                        FROM reservation WHERE montant_total > 0""")
        conn.commit()
        print(f"Réservations : {len(lignes)} (écart moyen entre séjours : {gap:.1f} j)")

    # Avis : sur 38 % des séjours terminés et confirmés.
    avis = [generer_avis(r, x["hotel"], x) for x in resas
            if x["statut"] == "CONFIRMEE" and x["depart"] <= date.today() and r.random() < .38]
    docs_hotels = [{k: v for k, v in h.items() if (k == "_id" or not k.startswith("_")) and k != "nb_chambres"} for h in hotels]
    for d in docs_hotels:
        d["cree_le"] = datetime.now(timezone.utc)
    db.hotels().insert_many(docs_hotels)
    for i in range(0, len(avis), 2000):
        db.avis().insert_many(avis[i:i + 2000])
    maj = [UpdateOne({"_id": d["_id"]}, {"$set": {"note_moyenne": round(d["m"], 2), "nb_avis": d["n"]}})
           for d in db.avis().aggregate([{"$group": {"_id": "$hotel_id", "m": {"$avg": "$note_globale"}, "n": {"$sum": 1}}}])]
    db.hotels().bulk_write(maj)
    print(f"Fiches MongoDB : {len(docs_hotels)} | avis : {len(avis)}")

    with db.pg() as conn:
        c = conn.execute("""SELECT (SELECT count(*) FROM hotel) AS hotels, (SELECT count(*) FROM chambre) AS chambres,
                                   (SELECT count(*) FROM reservation) AS reservations,
                                   (SELECT count(*) FROM reservation WHERE statut='CONFIRMEE') AS confirmees,
                                   (SELECT count(*) FROM paiement) AS paiements""").fetchone()
    print("PostgreSQL :", dict(c))
    print(f"Terminé en {time.perf_counter() - t0:.1f} s")


if __name__ == "__main__":
    main()

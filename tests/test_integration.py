"""Tests d'intégration : nécessitent PostgreSQL et MongoDB démarrés et le jeu de données chargé."""
import random
from datetime import date, timedelta

from app import db
from app.services import avis as avis_svc
from app.services import coherence


def dates_libres(decalage=0):
    arr = date(2027, 9, 1) + timedelta(days=random.randint(0, 60) + decalage)
    return arr, arr + timedelta(days=2)


def chambre_libre(client, arr, dep, voyageurs=1):
    for h in random.sample(range(1, 301), 30):
        r = client.get(f"/api/hotels/{h}/chambres", params={"du": arr, "au": dep, "voyageurs": voyageurs}).json()
        if r["chambres"]:
            return h, r["chambres"][0]
    raise AssertionError("aucune chambre libre")


def reserver(client, chambre_id, arr, dep, n=1, **extra):
    return client.post("/api/reservations", json={
        "chambre_id": chambre_id, "arrivee": str(arr), "depart": str(dep), "voyageurs": 1,
        "nom": f"Test {n}", "email": f"t{n}@test.local", "mode_paiement": "CARTE", **extra})


def test_sante(client):
    r = client.get("/api/sante")
    assert r.status_code == 200 and r.json()["postgresql"] == "ok" and r.json()["mongodb"] == "ok"


def test_volumes(client):
    with db.pg() as c:
        assert c.execute("SELECT count(*) AS n FROM hotel").fetchone()["n"] >= 300
        assert c.execute("SELECT count(*) AS n FROM reservation").fetchone()["n"] >= 50000
    assert db.hotels().count_documents({"statut": "ACTIF"}) >= 300


def test_recherche_filtres(client):
    arr, dep = dates_libres()
    r = client.get("/api/recherche", params={"ville": "Marrakech", "du": arr, "au": dep, "voyageurs": 2,
                                             "prix_max": 1500, "note_min": 3.5}).json()
    assert r["total"] > 0
    for h in r["resultats"]:
        assert h["ville"] == "Marrakech" and h["note"] >= 3.5 and h["prix_nuit"] <= 1500
        assert h["nb_chambres_libres"] >= 1


def test_recherche_sans_accents_et_casse(client):
    a = client.get("/api/recherche", params={"ville": "fes"}).json()["total"]
    b = client.get("/api/recherche", params={"ville": "Fès"}).json()["total"]
    assert a == b > 0


def test_dates_invalides(client):
    arr, _ = dates_libres()
    assert client.get("/api/recherche", params={"du": arr, "au": arr}).status_code == 422
    assert client.get("/api/recherche", params={"du": "2020-01-01", "au": "2020-01-03"}).json()["erreur"]["code"] == "dates_passees"


def test_reservation_puis_conflit_puis_annulation(client):
    arr, dep = dates_libres()
    h, ch = chambre_libre(client, arr, dep)
    r1 = reserver(client, ch["chambre_id"], arr, dep, 1)
    assert r1.status_code == 201 and r1.json()["code"].startswith("RSV-")
    assert r1.json()["montant_total"] == ch["total"]
    # la chambre a disparu des chambres libres
    libres = client.get(f"/api/hotels/{h}/chambres", params={"du": arr, "au": dep, "voyageurs": 1}).json()["chambres"]
    assert ch["chambre_id"] not in [c["chambre_id"] for c in libres]
    # chevauchement partiel refusé, jour de départ réutilisable
    assert reserver(client, ch["chambre_id"], arr + timedelta(days=1), dep + timedelta(days=2), 2).status_code == 409
    assert reserver(client, ch["chambre_id"], dep, dep + timedelta(days=2), 3).status_code == 201
    # annulation : paiement remboursé, dates de nouveau disponibles
    code = r1.json()["code"]
    a = client.post(f"/api/reservations/{code}/annulation", json={"email": "t1@test.local"}).json()
    assert a["statut"] == "ANNULEE" and a["paiement"]["statut"] == "REMBOURSE"
    assert reserver(client, ch["chambre_id"], arr, dep, 4).status_code == 201


def test_capacite_et_echec_paiement(client):
    arr, dep = dates_libres()
    h, ch = chambre_libre(client, arr, dep)
    r = client.post("/api/reservations", json={"chambre_id": ch["chambre_id"], "arrivee": str(arr), "depart": str(dep),
                    "voyageurs": 8, "nom": "Test", "email": "x@test.local"})
    assert r.status_code == 422 and r.json()["erreur"]["code"] == "capacite_depassee"
    r = reserver(client, ch["chambre_id"], arr, dep, 9, simuler_echec_paiement=True)
    assert r.status_code == 402
    with db.pg() as c:
        assert c.execute("SELECT count(*) AS n FROM reservation WHERE chambre_id=%s AND date_arrivee=%s",
                         (ch["chambre_id"], arr)).fetchone()["n"] == 0


def test_contrainte_sql_directe():
    """La contrainte d'exclusion protège même un accès SQL qui contourne l'API."""
    import psycopg
    arr, dep = dates_libres(70)
    with db.pg() as c:
        ch = c.execute("SELECT chambre_id FROM chambre LIMIT 1").fetchone()["chambre_id"]
    sql = """INSERT INTO reservation (code, chambre_id, date_arrivee, date_depart, nb_voyageurs, nom_client, email_client, montant_total)
             VALUES (%s, %s, %s, %s, 1, 'T', 'sql@test.local', 100)"""
    with db.pg() as c:
        c.execute(sql, ("RSV-TESTSQL1", ch, arr, dep))
    try:
        with db.pg() as c:
            c.execute(sql, ("RSV-TESTSQL2", ch, arr + timedelta(days=1), dep + timedelta(days=1)))
        raise AssertionError("le chevauchement aurait dû être refusé")
    except psycopg.errors.ExclusionViolation:
        pass


def test_avis_regles_et_cache_note(client):
    arr, dep = dates_libres()
    h, ch = chambre_libre(client, arr, dep)
    code = reserver(client, ch["chambre_id"], arr, dep, 10).json()["code"]
    corps = {"code_reservation": code, "email": "t10@test.local", "note_globale": 5, "titre": "Parfait", "type_voyageur": "couple",
             "commentaire": "Séjour très agréable, personnel attentionné.",
             "criteres": {"proprete": 5, "emplacement": 5, "service": 5, "confort": 5, "rapport_qualite_prix": 5}}
    assert client.post(f"/api/hotels/{h}/avis", json=corps).json()["erreur"]["code"] == "sejour_non_termine"

    with db.pg() as c:
        pris = {a["code_reservation"] for a in db.avis().find({}, {"code_reservation": 1})}
        passees = c.execute("""SELECT r.code, r.email_client, ch.hotel_id FROM reservation r JOIN chambre ch USING (chambre_id)
                               WHERE r.statut='CONFIRMEE' AND r.date_depart < current_date - 30 LIMIT 400""").fetchall()
    cible = next(p for p in passees if p["code"] not in pris)
    avant = db.hotels().find_one({"_id": cible["hotel_id"]})
    corps.update(code_reservation=cible["code"], email=cible["email_client"])
    r = client.post(f"/api/hotels/{cible['hotel_id']}/avis", json=corps)
    assert r.status_code == 201
    apres = db.hotels().find_one({"_id": cible["hotel_id"]})
    assert apres["nb_avis"] == avant["nb_avis"] + 1
    assert client.post(f"/api/hotels/{cible['hotel_id']}/avis", json=corps).json()["erreur"]["code"] == "avis_deja_publie"
    assert client.post(f"/api/hotels/{h}/avis", json=corps).json()["erreur"]["code"] in ("hotel_different", "reservation_introuvable")
    db.avis().delete_one({"code_reservation": cible["code"]})
    avis_svc.recalculer_note(cible["hotel_id"])
    assert db.hotels().find_one({"_id": cible["hotel_id"]})["nb_avis"] == avant["nb_avis"]


def test_agregations_avis(client):
    s = client.get("/api/hotels/5/avis/synthese").json()
    assert s["nb"] == sum(s["repartition"].values()) and 1 <= s["moyenne"] <= 5
    c = client.get("/api/avis/classement", params={"ville": "Rabat", "limite": 5}).json()
    assert [x["rang"] for x in c] == sorted(x["rang"] for x in c) and all(x["nb"] >= 5 for x in c)
    assert len(client.get("/api/avis/villes").json()) >= 10
    assert client.get("/api/hotels/5/avis/tendance").json()


def test_hotels_proches(client):
    r = client.get("/api/hotels/5/proches", params={"rayon_km": 8, "limite": 6}).json()["resultats"]
    d = [h["distance_km"] for h in r]
    assert r and d == sorted(d) and max(d) <= 8 and all(h["id"] != 5 for h in r)
    arr, dep = dates_libres()
    r = client.get("/api/proches", params={"lat": 31.63, "lng": -7.98, "rayon_km": 5, "du": arr, "au": dep}).json()["resultats"]
    assert all(h["nb_chambres_libres"] >= 1 for h in r)


def test_taux_occupation(client):
    du, au = date(2026, 8, 1), date(2026, 9, 1)
    r = client.get("/api/stats/occupation", params={"du": du, "au": au}).json()
    with db.pg() as c:
        brut = c.execute("""SELECT coalesce(sum(upper(periode * daterange(%s,%s)) - lower(periode * daterange(%s,%s))),0) AS n
                            FROM reservation WHERE statut='CONFIRMEE' AND periode && daterange(%s,%s)""", (du, au, du, au, du, au)).fetchone()["n"]
        chambres = c.execute("SELECT count(*) AS n FROM chambre").fetchone()["n"]
    assert r["global"]["nuits_occupees"] == brut
    assert r["global"]["nuits_disponibles"] == chambres * 31
    assert 0 < r["global"]["taux"] < 100


def hotel_payload(i, **kw):
    return {"id": i, "nom": f"Hôtel Test {i}", "ville": "Rabat", "etoiles": 3, "lat": 34.02, "lng": -6.84,
            "equipements": ["wifi"], "chambres": [{"categorie": "DOUBLE", "capacite": 2, "prix_nuit": 500}], **kw}


def test_creation_hotel_en_deux_temps(client):
    assert client.post("/api/admin/hotels", json=hotel_payload(9001)).status_code == 201
    assert client.get("/api/hotels/9001").json()["nom"] == "Hôtel Test 9001"
    arr, dep = dates_libres()
    assert client.get("/api/hotels/9001/chambres", params={"du": arr, "au": dep}).json()["chambres"]
    # échec simulé de MongoDB : compensation, aucun hôtel fantôme
    r = client.post("/api/admin/hotels", json=hotel_payload(9002, simuler_echec_mongo=True))
    assert r.status_code == 502
    with db.pg() as c:
        assert c.execute("SELECT count(*) AS n FROM hotel WHERE hotel_id = 9002").fetchone()["n"] == 0
    assert db.hotels().count_documents({"_id": 9002}) == 0


def test_detection_et_reparation_des_incoherences(client):
    with db.pg() as c:
        c.execute("INSERT INTO hotel (hotel_id, statut) VALUES (9003, 'EN_CREATION')")  # ancre sans fiche
    fiche = {"_id": 9004, "nom": "Fiche orpheline", "ville": "Rabat", "ville_norm": "rabat", "etoiles": 3, "type": "Hôtel",
             "localisation": {"type": "Point", "coordinates": [-6.8, 34.0]}, "statut": "ACTIF", "note_moyenne": 4.9, "nb_avis": 3}
    db.hotels().insert_one(fiche)  # fiche sans ancre, note obsolète
    v = coherence.verifier()
    assert 9003 in v["postgres_sans_fiche"] and 9004 in v["fiche_sans_postgres"] and not v["coherent"]
    rep = coherence.reparer()
    assert 9003 in rep["actions"]["hotels_postgres_supprimes"]
    assert db.hotels().find_one({"_id": 9004})["statut"] == "ORPHELIN"
    assert client.get("/api/hotels/9004").status_code == 404
    assert 9003 not in coherence.verifier()["postgres_sans_fiche"]

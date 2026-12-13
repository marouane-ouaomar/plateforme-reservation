import logging
from contextlib import asynccontextmanager
from datetime import date, timedelta

import psycopg
from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError

from . import bootstrap, config, db, media
from .catalogue import EQUIPEMENTS
from .errors import ApiError
from .schemas import AnnulationIn, AvisIn, HotelIn, ReservationIn
from .services import avis as avis_svc
from .services import coherence, disponibilites, hotels, reservations, stats

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("api")
WEB = config.ROOT / "web"


@asynccontextmanager
async def lifespan(_: FastAPI):
    bootstrap.init_all(attente_s=60)
    db.pool()
    yield
    db.close()


app = FastAPI(title="Plateforme de réservation", version="1.0.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")


# ------------------------------------------------------------------ erreurs
@app.exception_handler(ApiError)
async def _api_error(_: Request, e: ApiError):
    return JSONResponse(status_code=e.status, content={"erreur": {"code": e.code, "message": e.message}})


@app.exception_handler(PyMongoError)
async def _mongo_error(_: Request, e: PyMongoError):
    log.error("MongoDB indisponible : %s", e)
    return JSONResponse(status_code=503, content={"erreur": {"code": "mongodb_indisponible", "message": "Les fiches hôtels sont momentanément indisponibles. Réessayez dans un instant."}})


@app.exception_handler(psycopg.OperationalError)
async def _pg_error(_: Request, e: psycopg.OperationalError):
    log.error("PostgreSQL indisponible : %s", e)
    return JSONResponse(status_code=503, content={"erreur": {"code": "postgresql_indisponible", "message": "Les disponibilités sont momentanément indisponibles. Réessayez dans un instant."}})


# ------------------------------------------------------------------ référentiels
@app.get("/api/sante")
def sante():
    etat = {}
    try:
        with db.pg() as c:
            c.execute("SELECT 1")
        etat["postgresql"] = "ok"
    except Exception as e:  # noqa: BLE001
        etat["postgresql"] = f"erreur : {type(e).__name__}"
    try:
        db.mongo().admin.command("ping")
        etat["mongodb"] = "ok"
    except Exception as e:  # noqa: BLE001
        etat["mongodb"] = f"erreur : {type(e).__name__}"
    ok = all(v == "ok" for v in etat.values())
    return JSONResponse(status_code=200 if ok else 503, content={"statut": "ok" if ok else "degrade", **etat})


@app.get("/api/villes")
def villes():
    return hotels.lister_villes()


@app.get("/api/equipements")
def equipements():
    return [{"code": c, "libelle": v[0], "categorie": v[1]} for c, v in EQUIPEMENTS.items()]


# ------------------------------------------------------------------ recherche
@app.get("/api/recherche")
def recherche(
    ville: str | None = None,
    du: date | None = None,
    au: date | None = None,
    voyageurs: int = Query(2, ge=1, le=8),
    prix_min: float | None = Query(None, ge=0),
    prix_max: float | None = Query(None, ge=0),
    note_min: float | None = Query(None, ge=0, le=5),
    equipements: str | None = None,
    tri: str = "pertinence",
    page: int = Query(1, ge=1),
):
    codes = [c for c in (equipements or "").split(",") if c]
    return hotels.rechercher(ville, du, au, voyageurs, prix_min, prix_max, note_min, codes, tri, page)


@app.get("/api/proches")
def proches(lat: float = Query(ge=-90, le=90), lng: float = Query(ge=-180, le=180),
            rayon_km: float = Query(10, gt=0, le=200), limite: int = Query(12, ge=1, le=50),
            du: date | None = None, au: date | None = None, voyageurs: int = Query(2, ge=1, le=8)):
    return {"resultats": hotels.proches(lat, lng, rayon_km, limite, arrivee=du, depart=au, voyageurs=voyageurs)}


# ------------------------------------------------------------------ hôtels
@app.get("/api/hotels/{hotel_id}")
def hotel(hotel_id: int):
    return hotels.fiche(hotel_id)


@app.get("/api/hotels/{hotel_id}/chambres")
def chambres(hotel_id: int, du: date, au: date, voyageurs: int = Query(2, ge=1, le=8)):
    from .util import valider_sejour
    nuits = valider_sejour(du, au)
    return {"nuits": nuits, "chambres": disponibilites.chambres_libres(hotel_id, du, au, voyageurs)}


@app.get("/api/hotels/{hotel_id}/proches")
def hotels_proches(hotel_id: int, rayon_km: float = Query(15, gt=0, le=200), limite: int = Query(6, ge=1, le=20),
                   du: date | None = None, au: date | None = None, voyageurs: int = Query(2, ge=1, le=8)):
    return {"resultats": hotels.proches_de_hotel(hotel_id, rayon_km, limite, du, au, voyageurs)}


@app.get("/api/hotels/{hotel_id}/avis")
def liste_avis(hotel_id: int, page: int = Query(1, ge=1), tri: str = "recent"):
    return avis_svc.lister(hotel_id, page, tri)


@app.get("/api/hotels/{hotel_id}/avis/synthese")
def synthese_avis(hotel_id: int):
    return avis_svc.synthese(hotel_id)


@app.get("/api/hotels/{hotel_id}/avis/tendance")
def tendance_avis(hotel_id: int):
    return avis_svc.tendance(hotel_id=hotel_id)


@app.post("/api/hotels/{hotel_id}/avis", status_code=201)
def publier_avis(hotel_id: int, corps: AvisIn):
    return avis_svc.publier(hotel_id, corps.code_reservation, corps.email, corps.note_globale,
                            corps.criteres.model_dump(), corps.titre, corps.commentaire, corps.type_voyageur)


@app.get("/api/avis/classement")
def classement(ville: str | None = None, min_avis: int = Query(5, ge=1), limite: int = Query(10, ge=1, le=50)):
    return avis_svc.classement_hotels(ville, min_avis, limite)


@app.get("/api/avis/villes")
def classement_villes():
    return avis_svc.classement_villes()


@app.get("/api/avis/tendance")
def tendance_ville(ville: str):
    return avis_svc.tendance(ville=ville)


# ------------------------------------------------------------------ réservations
@app.post("/api/reservations", status_code=201)
def reserver(corps: ReservationIn):
    return reservations.creer(corps.chambre_id, corps.arrivee, corps.depart, corps.voyageurs,
                              corps.nom, corps.email, corps.mode_paiement, corps.simuler_echec_paiement)


@app.get("/api/reservations/{code}")
def reservation(code: str, email: str):
    return reservations.consulter(code, email)


@app.post("/api/reservations/{code}/annulation")
def annulation(code: str, corps: AnnulationIn):
    return reservations.annuler(code, corps.email)


# ------------------------------------------------------------------ statistiques
def _periode(du, au):
    au = au or date.today() + timedelta(days=1)
    du = du or au - timedelta(days=90)
    return du, au


@app.get("/api/stats/occupation")
def occupation(du: date | None = None, au: date | None = None, ville: str | None = None, hotel_id: int | None = None):
    du, au = _periode(du, au)
    return stats.occupation(du, au, ville, hotel_id)


@app.get("/api/stats/occupation/mensuelle")
def occupation_mensuelle(du: date | None = None, au: date | None = None, ville: str | None = None, hotel_id: int | None = None):
    du, au = _periode(du, au)
    return stats.occupation_mensuelle(du, au, ville, hotel_id)


# ------------------------------------------------------------------ administration / démo
@app.post("/api/admin/hotels", status_code=201)
def creer_hotel(corps: HotelIn):
    p = corps.model_dump()
    return coherence.creer_hotel(p, corps.simuler_echec_mongo)


@app.get("/api/admin/coherence")
def verifier_coherence():
    return coherence.verifier()


@app.post("/api/admin/coherence/reparer")
def reparer_coherence():
    return coherence.reparer()


@app.get("/api/demo/exemples")
def exemples():
    if not config.ENABLE_DEMO:
        raise ApiError(404, "desactive", "Les exemples de démonstration sont désactivés.")
    with db.pg() as conn:
        base = """SELECT code, email_client AS email FROM reservation
                  WHERE statut = 'CONFIRMEE' AND {} ORDER BY reservation_id LIMIT 1 OFFSET 7"""
        passee = conn.execute(base.format("date_depart < current_date - 10")).fetchone()
        future = conn.execute(base.format("date_arrivee > current_date + 20")).fetchone()
    return {"passee": passee, "future": future}


# ------------------------------------------------------------------ médias et interface
@app.get("/media/hotels/{hotel_id}/{n}.svg")
def photo(hotel_id: int, n: int):
    return Response(media.photo_svg(hotel_id, n), media_type="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/media/hero.svg")
def hero():
    return Response(media.hero_svg(), media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})


app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    return FileResponse(WEB / "assets" / "favicon.svg", media_type="image/svg+xml")


@app.get("/{chemin:path}", include_in_schema=False)
def spa(chemin: str):
    if chemin.startswith("api/") or chemin.startswith("media/"):
        raise ApiError(404, "introuvable", "Ressource introuvable.")
    return FileResponse(WEB / "index.html")

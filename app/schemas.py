from datetime import date

from pydantic import BaseModel, Field


class ReservationIn(BaseModel):
    chambre_id: int
    arrivee: date
    depart: date
    voyageurs: int = Field(ge=1, le=8)
    nom: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    mode_paiement: str = Field(default="CARTE", pattern="^(CARTE|VIREMENT|ESPECES)$")
    simuler_echec_paiement: bool = False


class AnnulationIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)


class Criteres(BaseModel):
    proprete: int = Field(ge=1, le=5)
    emplacement: int = Field(ge=1, le=5)
    service: int = Field(ge=1, le=5)
    confort: int = Field(ge=1, le=5)
    rapport_qualite_prix: int = Field(ge=1, le=5)


class AvisIn(BaseModel):
    code_reservation: str = Field(min_length=6, max_length=20)
    email: str = Field(min_length=5, max_length=120)
    note_globale: int = Field(ge=1, le=5)
    criteres: Criteres
    titre: str = Field(min_length=3, max_length=80)
    commentaire: str = Field(min_length=10, max_length=2000)
    type_voyageur: str


class ChambreIn(BaseModel):
    categorie: str = Field(pattern="^(SIMPLE|DOUBLE|TWIN|FAMILIALE|SUITE)$")
    capacite: int = Field(ge=1, le=8)
    prix_nuit: float = Field(gt=0)


class HotelIn(BaseModel):
    id: int = Field(ge=1)
    nom: str = Field(min_length=2, max_length=100)
    ville: str
    type: str = "Hôtel"
    etoiles: int = Field(ge=1, le=5)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    adresse: str | None = None
    description: str = ""
    equipements: list[str] = []
    chambres: list[ChambreIn] = Field(min_length=1, max_length=40)
    simuler_echec_mongo: bool = False

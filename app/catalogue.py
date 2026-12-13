"""Données de référence partagées par l'API et le générateur de données."""

# code: (libellé, catégorie)
EQUIPEMENTS = {
    "wifi": ("Wifi gratuit", "Général"),
    "clim": ("Climatisation", "Confort"),
    "chauffage": ("Chauffage", "Confort"),
    "petit_dejeuner": ("Petit-déjeuner inclus", "Restauration"),
    "restaurant": ("Restaurant", "Restauration"),
    "bar": ("Bar", "Restauration"),
    "piscine": ("Piscine", "Loisirs"),
    "plage": ("Accès direct à la plage", "Loisirs"),
    "salle_sport": ("Salle de sport", "Loisirs"),
    "spa": ("Spa et hammam", "Bien-être"),
    "parking": ("Parking gratuit", "Général"),
    "terrasse": ("Terrasse", "Général"),
    "navette": ("Navette aéroport", "Services"),
    "reception_24h": ("Réception 24 h/24", "Services"),
    "animaux": ("Animaux acceptés", "Général"),
    "accessible": ("Accès PMR", "Accessibilité"),
}

# nom, latitude, longitude, poids, côtier, médina (riads)
VILLES = [
    ("Marrakech", 31.6295, -7.9811, 7.0, False, True),
    ("Casablanca", 33.5731, -7.5898, 6.0, True, False),
    ("Agadir", 30.4278, -9.5981, 5.0, True, False),
    ("Tanger", 35.7595, -5.8340, 4.0, True, True),
    ("Fès", 34.0181, -5.0078, 4.0, False, True),
    ("Rabat", 34.0209, -6.8416, 3.0, True, True),
    ("Essaouira", 31.5085, -9.7595, 3.0, True, True),
    ("Chefchaouen", 35.1688, -5.2636, 2.0, False, True),
    ("Meknès", 33.8935, -5.5547, 2.0, False, True),
    ("Ouarzazate", 30.9335, -6.9370, 2.0, False, False),
    ("Tétouan", 35.5785, -5.3684, 1.5, True, True),
    ("Dakhla", 23.6848, -15.9580, 1.5, True, False),
    ("El Jadida", 33.2316, -8.5007, 1.5, True, False),
    ("Ifrane", 33.5228, -5.1106, 1.0, False, False),
    ("Merzouga", 31.0802, -4.0133, 1.0, False, False),
    ("Asilah", 35.4650, -6.0340, 1.0, True, True),
    ("Oujda", 34.6867, -1.9114, 1.0, False, False),
    ("Al Hoceïma", 35.2517, -3.9372, 1.0, True, False),
    ("Saïdia", 35.0869, -2.2310, 1.0, True, False),
]

CATEGORIES_CHAMBRE = ["SIMPLE", "DOUBLE", "TWIN", "FAMILIALE", "SUITE"]
LIBELLE_CATEGORIE = {
    "SIMPLE": "Chambre simple",
    "DOUBLE": "Chambre double",
    "TWIN": "Chambre twin",
    "FAMILIALE": "Chambre familiale",
    "SUITE": "Suite",
}
TYPES_VOYAGEUR = ["couple", "famille", "affaires", "solo", "amis"]
CRITERES = ["proprete", "emplacement", "service", "confort", "rapport_qualite_prix"]

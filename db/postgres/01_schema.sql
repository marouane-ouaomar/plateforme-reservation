-- Schéma PostgreSQL : disponibilités, tarifs par période, réservations, paiements.
-- Idempotent : peut être rejoué sans erreur (CREATE ... IF NOT EXISTS).

CREATE EXTENSION IF NOT EXISTS btree_gist;

-- Ancre relationnelle : l'identifiant hotel_id est le même que le _id de la fiche MongoDB.
CREATE TABLE IF NOT EXISTS hotel (
    hotel_id  integer     PRIMARY KEY,
    statut    text        NOT NULL DEFAULT 'ACTIF'
              CHECK (statut IN ('EN_CREATION', 'ACTIF', 'SUSPENDU')),
    cree_le   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chambre (
    chambre_id  integer  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hotel_id    integer  NOT NULL REFERENCES hotel (hotel_id) ON DELETE CASCADE,
    numero      text     NOT NULL,
    categorie   text     NOT NULL
                CHECK (categorie IN ('SIMPLE', 'DOUBLE', 'TWIN', 'FAMILIALE', 'SUITE')),
    capacite    smallint NOT NULL CHECK (capacite BETWEEN 1 AND 8),
    UNIQUE (hotel_id, numero)
);
CREATE INDEX IF NOT EXISTS idx_chambre_hotel ON chambre (hotel_id);

-- Tarif par période : une chambre ne peut pas avoir deux tarifs sur la même nuit.
CREATE TABLE IF NOT EXISTS tarif_periode (
    tarif_id    integer       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chambre_id  integer       NOT NULL REFERENCES chambre (chambre_id) ON DELETE CASCADE,
    periode     daterange     NOT NULL,
    prix_nuit   numeric(10,2) NOT NULL CHECK (prix_nuit > 0),
    libelle     text          NOT NULL,
    CONSTRAINT tarif_periode_bornes
        CHECK (NOT isempty(periode) AND lower_inc(periode) AND NOT upper_inc(periode)),
    CONSTRAINT tarif_periode_sans_chevauchement
        EXCLUDE USING gist (chambre_id WITH =, periode WITH &&)
);

-- Réservation : [date_arrivee, date_depart[ , la nuit du départ reste libre.
-- La contrainte d'exclusion interdit deux réservations CONFIRMEE
-- de la même chambre sur des dates qui se chevauchent.
CREATE TABLE IF NOT EXISTS reservation (
    reservation_id  bigint        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code            text          NOT NULL UNIQUE,
    chambre_id      integer       NOT NULL REFERENCES chambre (chambre_id),
    date_arrivee    date          NOT NULL,
    date_depart     date          NOT NULL,
    nb_voyageurs    smallint      NOT NULL CHECK (nb_voyageurs > 0),
    nom_client      text          NOT NULL,
    email_client    text          NOT NULL,
    statut          text          NOT NULL DEFAULT 'CONFIRMEE'
                    CHECK (statut IN ('CONFIRMEE', 'ANNULEE')),
    montant_total   numeric(10,2) NOT NULL CHECK (montant_total >= 0),
    cree_le         timestamptz   NOT NULL DEFAULT now(),
    periode         daterange     GENERATED ALWAYS AS
                    (daterange(date_arrivee, date_depart, '[)')) STORED,
    CONSTRAINT reservation_dates_valides CHECK (date_depart > date_arrivee),
    CONSTRAINT reservation_pas_de_chevauchement
        EXCLUDE USING gist (chambre_id WITH =, periode WITH &&)
        WHERE (statut = 'CONFIRMEE')
);
CREATE INDEX IF NOT EXISTS idx_reservation_periode
    ON reservation USING gist (periode) WHERE statut = 'CONFIRMEE';
CREATE INDEX IF NOT EXISTS idx_reservation_email ON reservation (lower(email_client));

CREATE TABLE IF NOT EXISTS paiement (
    paiement_id     bigint        GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reservation_id  bigint        NOT NULL REFERENCES reservation (reservation_id) ON DELETE CASCADE,
    montant         numeric(10,2) NOT NULL CHECK (montant > 0),
    mode            text          NOT NULL CHECK (mode IN ('CARTE', 'VIREMENT', 'ESPECES')),
    statut          text          NOT NULL CHECK (statut IN ('PAYE', 'REMBOURSE')),
    paye_le         timestamptz   NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_paiement_reservation ON paiement (reservation_id);

-- Taux d'occupation = nuitées vendues / (chambres x nuits de la période).
CREATE OR REPLACE FUNCTION taux_occupation(p_debut date, p_fin date)
RETURNS TABLE (hotel_id integer, nb_chambres integer, nuits_disponibles bigint,
               nuits_occupees bigint, taux numeric)
LANGUAGE sql STABLE AS $$
    WITH p AS (
        SELECT daterange(p_debut, p_fin, '[)') AS per, (p_fin - p_debut) AS nuits
    ),
    salles AS (
        SELECT c.hotel_id, count(*)::integer AS nb FROM chambre c GROUP BY c.hotel_id
    ),
    occ AS (
        SELECT c.hotel_id,
               sum(upper(r.periode * p.per) - lower(r.periode * p.per))::bigint AS nuits_occ
        FROM reservation r
        JOIN chambre c ON c.chambre_id = r.chambre_id
        CROSS JOIN p
        WHERE r.statut = 'CONFIRMEE' AND r.periode && p.per
        GROUP BY c.hotel_id
    )
    SELECT s.hotel_id,
           s.nb,
           s.nb::bigint * p.nuits,
           coalesce(o.nuits_occ, 0),
           round(100.0 * coalesce(o.nuits_occ, 0) / (s.nb::numeric * p.nuits), 2)
    FROM salles s
    CROSS JOIN p
    LEFT JOIN occ o ON o.hotel_id = s.hotel_id
$$;

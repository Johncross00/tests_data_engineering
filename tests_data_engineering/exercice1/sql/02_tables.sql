CREATE TABLE core.marches (
    code_marche  VARCHAR(20) PRIMARY KEY,
    nom_marche   VARCHAR(150) NOT NULL,
    prefecture   VARCHAR(100) NOT NULL,
    region       VARCHAR(100) NOT NULL
);

CREATE TABLE core.unites_conversion (
    produit                VARCHAR(100) NOT NULL,
    unite                  VARCHAR(50)  NOT NULL,
    quantite_equivalente   NUMERIC(18, 6) NOT NULL,
    unite_reference        VARCHAR(10) NOT NULL,
    PRIMARY KEY (produit, unite),
    CONSTRAINT chk_quantite_positive CHECK (quantite_equivalente > 0),
    CONSTRAINT chk_unite_reference CHECK (unite_reference IN ('kg', 'l'))
);

CREATE TABLE core.releves (
    releve_id         VARCHAR(40) PRIMARY KEY,
    date_releve       DATE NOT NULL,
    date_saisie       TIMESTAMP,
    code_marche       VARCHAR(20) NOT NULL REFERENCES core.marches (code_marche),
    produit           VARCHAR(100) NOT NULL,
    unite_origine     VARCHAR(50) NOT NULL,
    prix_original     NUMERIC(18, 4) NOT NULL,
    devise_originale  VARCHAR(10) NOT NULL,
    prix_xof          NUMERIC(18, 4) NOT NULL,
    prix_reference    NUMERIC(18, 4) NOT NULL,
    enqueteur         VARCHAR(50),
    annee             INTEGER NOT NULL,
    mois              INTEGER NOT NULL,
    semaine_iso       INTEGER NOT NULL,
    region            VARCHAR(100) NOT NULL,
    fichier_source    VARCHAR(255) NOT NULL,
    date_chargement   TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_prix_original CHECK (prix_original > 0),
    CONSTRAINT chk_prix_xof CHECK (prix_xof > 0),
    CONSTRAINT chk_prix_reference CHECK (prix_reference > 0),
    CONSTRAINT chk_devise CHECK (devise_originale IN ('XOF', 'EUR')),
    CONSTRAINT chk_mois CHECK (mois BETWEEN 1 AND 12),
    CONSTRAINT chk_semaine CHECK (semaine_iso BETWEEN 1 AND 53)
);

CREATE TABLE staging.releves_bruts (
    id              BIGSERIAL PRIMARY KEY,
    fichier_source  VARCHAR(255) NOT NULL,
    numero_ligne    INTEGER NOT NULL,
    releve_id       TEXT,
    date_releve     TEXT,
    code_marche     TEXT,
    produit         TEXT,
    unite           TEXT,
    prix            TEXT,
    devise          TEXT,
    enqueteur       TEXT,
    date_saisie     TEXT,
    date_ingestion  TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE staging.ingestion_fichiers (
    id                    BIGSERIAL PRIMARY KEY,
    nom                   VARCHAR(255) NOT NULL,
    empreinte             CHAR(64) NOT NULL,
    horodatage            TIMESTAMP NOT NULL DEFAULT NOW(),
    lignes_lues           INTEGER NOT NULL,
    lignes_acceptees      INTEGER NOT NULL,
    lignes_rejetees       INTEGER NOT NULL,
    doublons_ecartes      INTEGER NOT NULL,
    versions_corrigees    INTEGER NOT NULL,
    lignes_inserees       INTEGER NOT NULL,
    lignes_mises_a_jour   INTEGER NOT NULL,
    statut                VARCHAR(20) NOT NULL,
    CONSTRAINT uq_empreinte UNIQUE (empreinte),
    CONSTRAINT chk_statut CHECK (statut IN ('SUCCES', 'ECHEC')),
    CONSTRAINT chk_compteurs CHECK (
        lignes_lues >= 0 AND lignes_acceptees >= 0 AND lignes_rejetees >= 0
    )
);

CREATE TABLE quarantaine.rejets (
    id              BIGSERIAL PRIMARY KEY,
    fichier_source  VARCHAR(255) NOT NULL,
    numero_ligne    INTEGER NOT NULL,
    ligne_brute     TEXT NOT NULL,
    releve_id       TEXT,
    motif           VARCHAR(80) NOT NULL,
    date_rejet      TIMESTAMP NOT NULL DEFAULT NOW()
);

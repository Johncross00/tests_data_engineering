CREATE TABLE brut.messages (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recu_le     TIMESTAMPTZ NOT NULL DEFAULT now(),
    payload     TEXT NOT NULL,
    traite_le   TIMESTAMPTZ
);

CREATE INDEX messages_a_traiter_idx
    ON brut.messages (id)
    WHERE traite_le IS NULL;

CREATE TABLE brut.progression (
    source          TEXT PRIMARY KEY,
    derniere_ligne  INTEGER NOT NULL CHECK (derniere_ligne >= 0),
    terminee_le     TIMESTAMPTZ
);

CREATE TABLE core.evenements (
    event_id         TEXT PRIMARY KEY,
    transaction_id   TEXT NOT NULL,
    type             TEXT NOT NULL,
    horodatage       TIMESTAMPTZ NOT NULL,
    montant_xof      BIGINT NOT NULL,
    service_code     TEXT NOT NULL,
    canal            TEXT NOT NULL,
    region           TEXT,
    motif_echec      TEXT,
    schema_version   SMALLINT NOT NULL,
    message_id       BIGINT NOT NULL UNIQUE REFERENCES brut.messages (id),
    traite_le        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_type CHECK (type IN ('INITIE', 'REUSSI', 'ECHOUE', 'REMBOURSE')),
    CONSTRAINT chk_canal CHECK (canal IN ('TMONEY', 'FLOOZ', 'CARTE')),
    CONSTRAINT chk_montant CHECK (montant_xof > 0),
    CONSTRAINT chk_version CHECK (schema_version IN (1, 2))
);

CREATE INDEX evenements_transaction_idx ON core.evenements (transaction_id);
CREATE INDEX evenements_horodatage_idx ON core.evenements (horodatage);

CREATE TABLE core.doublons (
    message_id  BIGINT PRIMARY KEY REFERENCES brut.messages (id),
    event_id    TEXT NOT NULL,
    identique   BOOLEAN NOT NULL
);

CREATE TABLE rejets.messages (
    message_id  BIGINT PRIMARY KEY REFERENCES brut.messages (id),
    motif       TEXT NOT NULL
);

CREATE TABLE core.services (
    service_code            TEXT PRIMARY KEY,
    libelle                 TEXT NOT NULL,
    montant_reference_xof   BIGINT NOT NULL CHECK (montant_reference_xof > 0)
);

CREATE TABLE core.releve_tmoney (
    transaction_id        TEXT PRIMARY KEY,
    reference_operateur   TEXT NOT NULL,
    montant               BIGINT NOT NULL CHECK (montant > 0),
    date_operation        TEXT NOT NULL
);

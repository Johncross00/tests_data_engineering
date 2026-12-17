CREATE VIEW core.v_terminaison AS
SELECT DISTINCT ON (transaction_id)
    transaction_id,
    event_id,
    canal,
    service_code,
    region,
    type,
    horodatage,
    montant_xof
FROM core.evenements
WHERE type IN ('REUSSI', 'ECHOUE')
ORDER BY transaction_id, horodatage DESC, event_id DESC;

CREATE VIEW core.v_transactions AS
WITH faits AS (
    SELECT
        transaction_id,
        max(horodatage) FILTER (WHERE type = 'INITIE') AS horodatage_initie,
        max(horodatage) FILTER (WHERE type = 'REUSSI') AS horodatage_reussi,
        max(horodatage) FILTER (WHERE type = 'ECHOUE') AS horodatage_echec,
        max(horodatage) FILTER (WHERE type = 'REMBOURSE') AS horodatage_rembourse,
        max(montant_xof) FILTER (WHERE type = 'INITIE') AS montant_initie,
        max(montant_xof) FILTER (WHERE type = 'REUSSI') AS montant_reussi,
        max(montant_xof) FILTER (WHERE type = 'ECHOUE') AS montant_echec,
        max(montant_xof) FILTER (WHERE type = 'REMBOURSE') AS montant_rembourse,
        max(service_code) FILTER (WHERE type = 'INITIE') AS service_initie,
        max(canal) FILTER (WHERE type = 'INITIE') AS canal_initie,
        max(region) FILTER (WHERE type = 'INITIE') AS region_initie
    FROM core.evenements
    GROUP BY transaction_id
)
SELECT
    f.transaction_id,
    CASE
        WHEN f.horodatage_rembourse IS NOT NULL THEN 'REMBOURSE'
        WHEN i.type IS NOT NULL THEN i.type
        ELSE 'INITIE'
    END AS etat,
    COALESCE(i.service_code, f.service_initie) AS service_code,
    COALESCE(i.canal, f.canal_initie) AS canal,
    COALESCE(i.region, f.region_initie) AS region,
    f.montant_initie,
    f.montant_reussi,
    f.montant_echec,
    f.montant_rembourse,
    f.horodatage_initie,
    f.horodatage_reussi,
    f.horodatage_echec,
    f.horodatage_rembourse,
    (
        f.montant_initie IS NOT NULL
        AND f.montant_reussi IS NOT NULL
        AND f.montant_initie <> f.montant_reussi
    ) AS montant_divergent
FROM faits f
LEFT JOIN core.v_terminaison i ON i.transaction_id = f.transaction_id;

CREATE VIEW core.v_montants_divergents AS
SELECT
    t.transaction_id,
    t.service_code,
    s.montant_reference_xof,
    t.montant_initie,
    t.montant_reussi,
    t.montant_reussi - t.montant_initie AS ecart_xof,
    t.etat
FROM core.v_transactions t
LEFT JOIN core.services s ON s.service_code = t.service_code
WHERE t.montant_divergent;

CREATE VIEW core.v_net_encaisse AS
SELECT
    canal,
    count(*) AS transactions,
    sum(montant_reussi) AS montant_xof
FROM core.v_transactions
WHERE etat = 'REUSSI'
GROUP BY canal;

CREATE VIEW core.v_indicateurs_15min AS
SELECT
    date_bin(
        '15 minutes',
        horodatage,
        TIMESTAMPTZ '2026-11-01 00:00:00+00'
    ) AS fenetre_debut,
    canal,
    service_code,
    count(*) FILTER (WHERE type = 'INITIE') AS nb_initie,
    count(*) FILTER (WHERE type = 'REUSSI') AS nb_reussi,
    count(*) FILTER (WHERE type = 'ECHOUE') AS nb_echoue,
    count(*) FILTER (WHERE type = 'REMBOURSE') AS nb_rembourse,
    coalesce(sum(montant_xof) FILTER (WHERE type = 'REUSSI'), 0) AS montant_reussi_xof,
    coalesce(sum(montant_xof) FILTER (WHERE type = 'REMBOURSE'), 0) AS montant_rembourse_xof
FROM core.evenements
GROUP BY 1, 2, 3;

CREATE VIEW core.v_alertes AS
SELECT
    date_bin(
        '15 minutes',
        horodatage,
        TIMESTAMPTZ '2026-11-01 00:00:00+00'
    ) AS fenetre_debut,
    canal,
    count(*) AS nb_terminees,
    count(*) FILTER (WHERE type = 'ECHOUE') AS nb_echecs,
    count(*) FILTER (WHERE type = 'REUSSI') AS nb_reussites,
    round(
        count(*) FILTER (WHERE type = 'ECHOUE')::numeric / count(*),
        4
    ) AS taux_echec
FROM core.v_terminaison
GROUP BY 1, 2
HAVING count(*) >= 10
   AND count(*) FILTER (WHERE type = 'ECHOUE')::numeric / count(*) > 0.40;

CREATE VIEW core.v_desordre AS
WITH ordonne AS (
    SELECT
        e.horodatage,
        max(e.horodatage) OVER (
            ORDER BY e.message_id
            ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
        ) AS max_vu_avant
    FROM core.evenements e
)
SELECT
    count(*) FILTER (WHERE horodatage < max_vu_avant) AS evenements_en_retard,
    max(max_vu_avant - horodatage) FILTER (WHERE horodatage < max_vu_avant) AS retard_max
FROM ordonne;

CREATE VIEW core.v_retard_traitement AS
SELECT
    count(*) AS evenements,
    round(
        percentile_cont(0.5) WITHIN GROUP (
            ORDER BY extract(epoch FROM (e.traite_le - m.recu_le))
        )::numeric,
        3
    ) AS mediane_secondes,
    round(
        percentile_cont(0.95) WITHIN GROUP (
            ORDER BY extract(epoch FROM (e.traite_le - m.recu_le))
        )::numeric,
        3
    ) AS p95_secondes,
    max(e.traite_le - m.recu_le) AS retard_max
FROM core.evenements e
JOIN brut.messages m ON m.id = e.message_id;

CREATE VIEW core.v_rapprochement_tmoney AS
SELECT
    o.transaction_id,
    o.reference_operateur,
    o.montant AS montant_operateur,
    s.montant_xof AS montant_plateforme,
    t.etat,
    CASE
        WHEN s.transaction_id IS NULL AND t.transaction_id IS NULL THEN 'absent_plateforme'
        WHEN s.transaction_id IS NULL THEN 'declare_reussi_mais_non_abouti'
        WHEN o.montant <> s.montant_xof THEN 'montant_different'
        WHEN t.etat = 'REMBOURSE' THEN 'rembourse_ensuite'
        ELSE 'concordant'
    END AS categorie
FROM core.releve_tmoney o
LEFT JOIN core.evenements s
    ON s.transaction_id = o.transaction_id
   AND s.type = 'REUSSI'
   AND s.canal = 'TMONEY'
LEFT JOIN core.v_transactions t
    ON t.transaction_id = o.transaction_id;

CREATE VIEW core.v_succes_absents_tmoney AS
SELECT s.transaction_id, s.montant_xof, t.etat
FROM core.evenements s
JOIN core.v_transactions t ON t.transaction_id = s.transaction_id
WHERE s.type = 'REUSSI'
  AND s.canal = 'TMONEY'
  AND NOT EXISTS (
      SELECT 1
      FROM core.releve_tmoney o
      WHERE o.transaction_id = s.transaction_id
  );

CREATE VIEW core.v_ecarts_tmoney AS
SELECT categorie, count(*) AS nombre
FROM core.v_rapprochement_tmoney
GROUP BY categorie
UNION ALL
SELECT 'succes_absent_du_releve'::text, count(*)
FROM core.v_succes_absents_tmoney;

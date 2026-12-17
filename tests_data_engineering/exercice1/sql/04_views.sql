CREATE VIEW core.v_prix_mensuels AS
WITH agregat AS (
    SELECT
        annee,
        mois,
        region,
        produit,
        ROUND(AVG(prix_reference), 2) AS prix_moyen,
        ROUND(
            (PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY prix_reference))::numeric,
            2
        ) AS prix_median,
        COUNT(*) AS nb_releves
    FROM core.releves
    GROUP BY annee, mois, region, produit
),
evolution AS (
    SELECT
        annee,
        mois,
        region,
        produit,
        prix_moyen,
        prix_median,
        nb_releves,
        LAG(prix_median) OVER (
            PARTITION BY region, produit
            ORDER BY annee, mois
        ) AS prix_median_precedent
    FROM agregat
)
SELECT
    annee,
    mois,
    region,
    produit,
    prix_moyen,
    prix_median,
    nb_releves,
    CASE
        WHEN prix_median_precedent IS NULL OR prix_median_precedent = 0 THEN NULL
        ELSE ROUND((prix_median - prix_median_precedent) / prix_median_precedent * 100, 2)
    END AS variation_pct
FROM evolution;

CREATE VIEW core.v_alertes_hausse AS
SELECT
    annee,
    mois,
    region,
    produit,
    prix_median,
    variation_pct
FROM core.v_prix_mensuels
WHERE variation_pct > 15;

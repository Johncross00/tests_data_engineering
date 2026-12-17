SELECT nom, lignes_lues, doublons_ecartes, versions_corrigees,
       lignes_acceptees, lignes_rejetees, lignes_inserees, lignes_mises_a_jour, statut
FROM staging.ingestion_fichiers
ORDER BY horodatage, nom;

SELECT fichier_source, motif, COUNT(*) AS nb
FROM quarantaine.rejets
GROUP BY fichier_source, motif
ORDER BY fichier_source, motif;

SELECT motif, COUNT(*) AS nb
FROM quarantaine.rejets
GROUP BY motif
ORDER BY nb DESC, motif;

SELECT COUNT(*) AS releves_valides FROM core.releves;

SELECT mois,
       ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY prix_reference))::numeric, 2) AS prix_median_xof_kg,
       COUNT(*) AS nb_releves
FROM core.releves
WHERE produit = 'Maïs'
GROUP BY mois
ORDER BY mois;

SELECT region, produit, annee, mois, variation_pct
FROM core.v_prix_mensuels
WHERE variation_pct IS NOT NULL
ORDER BY variation_pct DESC
LIMIT 5;

SELECT COUNT(*) AS nb_alertes FROM core.v_alertes_hausse;

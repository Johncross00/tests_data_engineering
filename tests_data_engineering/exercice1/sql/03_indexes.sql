CREATE INDEX idx_ingestion_nom ON staging.ingestion_fichiers (nom);

CREATE INDEX idx_bruts_fichier ON staging.releves_bruts (fichier_source, numero_ligne);

CREATE INDEX idx_releves_mois_region_produit
    ON core.releves (annee, mois, region, produit);

CREATE INDEX idx_releves_produit_mois
    ON core.releves (produit, annee, mois);

CREATE INDEX idx_releves_marche ON core.releves (code_marche);

CREATE INDEX idx_rejets_fichier_motif ON quarantaine.rejets (fichier_source, motif);

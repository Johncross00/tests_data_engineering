\pset pager off
SET TIME ZONE 'UTC';

\echo === Reconciliation ===
SELECT
    (SELECT count(*) FROM brut.messages) AS recus,
    (SELECT count(*) FROM core.evenements) AS evenements,
    (SELECT count(*) FROM core.doublons) AS doublons,
    (SELECT count(*) FROM rejets.messages) AS rejets;

\echo === Rejets ===
SELECT motif, count(*) AS nombre
FROM rejets.messages
GROUP BY motif
ORDER BY motif;

SELECT count(*) AS rejets FROM rejets.messages;

\echo === Doublons ===
SELECT
    count(*) AS doublons,
    count(*) FILTER (WHERE NOT identique) AS payloads_differents
FROM core.doublons;

\echo === Evenements et transactions ===
SELECT count(*) AS evenements FROM core.evenements;
SELECT count(*) AS transactions FROM core.v_transactions;

\echo === Etats ===
SELECT etat, count(*) AS nombre
FROM core.v_transactions
GROUP BY etat
ORDER BY etat;

\echo === Net encaisse (reussies, hors remboursees) ===
SELECT canal, transactions, montant_xof
FROM core.v_net_encaisse
ORDER BY canal;

SELECT coalesce(sum(montant_xof), 0) AS net_xof
FROM core.v_net_encaisse;

\echo === Montants reussis differents du montant initie ===
SELECT count(*) AS montants_divergents FROM core.v_montants_divergents;

\echo === Alertes (15 min UTC, par canal) ===
SELECT
    fenetre_debut AT TIME ZONE 'UTC' AS fenetre_debut_utc,
    canal,
    nb_terminees,
    nb_echecs,
    nb_reussites,
    taux_echec
FROM core.v_alertes
ORDER BY fenetre_debut, canal;

\echo === Desordre d arrivee ===
SELECT evenements_en_retard, retard_max FROM core.v_desordre;

\echo === Ecarts TMoney ===
SELECT categorie, nombre
FROM core.v_ecarts_tmoney
ORDER BY categorie;

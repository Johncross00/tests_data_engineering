COPY core.services (service_code, libelle, montant_reference_xof)
FROM '/data/services_ref.csv'
WITH (FORMAT csv, HEADER true, ENCODING 'UTF8');

COPY core.releve_tmoney (transaction_id, reference_operateur, montant, date_operation)
FROM '/data/releve_operateur_tmoney_2026-11.csv'
WITH (FORMAT csv, HEADER true, DELIMITER ';', ENCODING 'UTF8');

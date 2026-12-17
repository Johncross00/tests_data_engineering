# Relevés de prix des marchés — pipeline batch incrémental

Chargement reproductible des exports mensuels (octobre, novembre, décembre 2026) vers PostgreSQL : nettoyage, rejet tracé, une ligne valide par `releve_id`, vues de prix et d'alerte.

## Démarrage

Prérequis : Docker avec Compose v2.

```bash
cd exercice1
cp .env.example .env          
docker compose up --build
```

PostgreSQL devient prêt (healthcheck `pg_isready`), puis le service `ingestion` lit `inbox/*.csv` dans l'ordre des noms, commit chaque fichier, et s'arrête. La base reste démarrée. Les mots de passe viennent de `.env`, jamais du code. Les données Postgres sont dans le volume `postgres_data`.

Les trois exports sont déjà dans `inbox/`. Une copie de travail est dans `data/fichiers/`. Les référentiels sont dans `data/`.

Contrôles :

```bash
docker compose exec -T postgres psql -U data_engineer -d marches_agricoles -f /controle.sql
```

Journal seul :

```bash
docker compose exec -T postgres psql -U data_engineer -d marches_agricoles -c "SELECT nom, lignes_lues, doublons_ecartes, versions_corrigees, lignes_acceptees, lignes_rejetees, lignes_inserees, lignes_mises_a_jour, statut FROM staging.ingestion_fichiers ORDER BY horodatage, nom;"
```

### Dépôt un par un

Les logs affichent le journal après chaque fichier, y compris quand les trois sont déjà dans l'inbox : chacun est commité avant le suivant.

Pour rejouer l'arrivée mensuelle sur une base vide :

```bash
docker compose down -v
mkdir -p inbox-vide && rm -rf inbox && mv inbox-vide inbox
docker compose up -d postgres
cp data/fichiers/releves_prix_2026-10.csv inbox/ && docker compose run --rm ingestion
cp data/fichiers/releves_prix_2026-11.csv inbox/ && docker compose run --rm ingestion
cp data/fichiers/releves_prix_2026-12.csv inbox/ && docker compose run --rm ingestion
```

PowerShell, même séquence : `docker compose down -v`, vider `inbox`, `docker compose up -d postgres`, puis `copy` et `docker compose run --rm ingestion` après chaque fichier.

### Rejeu et fichier renommé

```bash
docker compose run --rm ingestion
copy inbox\releves_prix_2026-10.csv inbox\octobre_renomme.csv
docker compose run --rm ingestion
del inbox\octobre_renomme.csv
```

Le second passage et la copie renommée sont ignorés (même empreinte SHA-256). Les comptes de `core.releves` et de `quarantaine.rejets` ne bougent pas.

Pour tout reconstruire : `docker compose down -v` puis `docker compose up --build`.

Tests des règles, sans Docker :

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

## Architecture

```text
inbox/*.csv
    → lecture (encodage, séparateur, empreinte)
    → moteur (alias, dates, devises, unités, doublons, aberrant)
    → une transaction PostgreSQL
         staging.releves_bruts        lignes telles que lues
         staging.ingestion_fichiers   journal
         core.releves                 une ligne par releve_id
         quarantaine.rejets           ligne brute + motif
core.marches et core.unites_conversion sont chargés depuis data/ à chaque démarrage (upsert).
core.v_prix_mensuels et core.v_alertes_hausse sont des vues.
```

`numero_ligne` est le numéro de ligne du fichier (l'en-tête est la ligne 1).

Priorité du premier motif : identifiant vide, date absente / invalide / future, marché hors référentiel, produit hors périmètre, unité non convertible, devise inconnue, prix absent / non numérique / nul / négatif, puis prix aberrant.

## Règle d'aberrance

Après conversion en XOF par kg ou par litre, un prix est aberrant s'il est **strictement supérieur à 3 fois la médiane** du même produit sur le même mois, ou **strictement inférieur au tiers** de cette médiane. Le groupe doit contenir au moins 5 prix. La médiane de détection est calculée sur les candidats du fichier et sur les relevés déjà acceptés des autres identifiants.

Sur ce jeu, les prix écartés valent environ 100 fois la médiane (un prix de sac saisi comme un prix unitaire, par exemple un gari à 42 000 XOF/kg en décembre contre une médiane d'environ 430). L'écart d'un marché à l'autre, pour un produit et un mois, reste d'environ ±20 % : le seuil 3 ne les touche pas. Une MAD×3 les aurait rejetés, parce que la dispersion légitime est déjà plus grande que 3 écarts médians.

Le mois est celui de `date_releve`, pas celui du nom du fichier. Une correction de novembre arrivée dans le fichier de décembre est jugée avec les prix de novembre.

## Chiffres de contrôle

Produits avec `DATE_REFERENCE=2026-12-31`, seuil 3, taux 655,957. La requête qui les reproduit est `controle.sql`.

Identité de chaque fichier :

`lignes lues = doublons exacts + versions intra-fichier écartées + lignes acceptées + lignes rejetées`

`versions corrigées` = versions intra-fichier écartées + mises à jour d'un `releve_id` déjà en base. En décembre, les 60 versions corrigées sont incluses dans les 666 acceptées (ce sont des mises à jour, pas des lignes en plus).

| Fichier | Lues | Doublons exacts | Versions corrigées | Acceptées | Rejetées | Insérées | Mises à jour |
|---|---:|---:|---:|---:|---:|---:|---:|
| releves_prix_2026-10.csv | 1284 | 18 | 15 | 1222 | 29 | 1222 | 0 |
| releves_prix_2026-11.csv | 1230 | 18 | 0 | 1172 | 40 | 1172 | 0 |
| releves_prix_2026-12.csv | 694 | 9 | 60 | 666 | 19 | 606 | 60 |
| **Total** | **3208** | **45** | **75** | **3060** | **88** | **3000** | **60** |

Relevés valides en base : **3000** (3 060 acceptations − 60 mises à jour).

Rejets par motif :

| Motif | Octobre | Novembre | Décembre | Total |
|---|---:|---:|---:|---:|
| date_invalide | 8 | 8 | 1 | 17 |
| marche_absent | 2 | 10 | 5 | 17 |
| prix_aberrant | 3 | 5 | 6 | 14 |
| produit_hors_perimetre | 4 | 2 | 2 | 8 |
| date_future | 1 | 4 | 2 | 7 |
| prix_nul | 1 | 5 | 1 | 7 |
| prix_non_numerique | 3 | 2 | 1 | 6 |
| prix_absent | 3 | 2 | 0 | 5 |
| unite_non_convertible | 2 | 2 | 0 | 4 |
| prix_negatif | 1 | 0 | 1 | 2 |
| date_absente | 1 | 0 | 0 | 1 |
| **Total** | **29** | **40** | **19** | **88** |

Prix médian national du maïs, XOF/kg (`PERCENTILE_CONT(0.5)` arrondi à 2 décimales) :

| Mois | Médiane | Relevés |
|---|---:|---:|
| Octobre 2026 | 238,00 | 129 |
| Novembre 2026 | 222,05 | 124 |
| Décembre 2026 | 216,00 | 58 |

`core.v_alertes_hausse` est vide (0 ligne). La plus forte hausse est la tomate fraîche sur les Plateaux en novembre : **+9,62 %**. Suivent la tomate fraîche en Maritime (+8,93 %) et le riz importé à Grand Lomé (+8,30 %). Le maïs national passe de 238 à 222,05 (−6,7 %) puis à 216 (−2,7 %).

La médiane de novembre n'est pas la même juste après le fichier de novembre : elle vaut alors 223,55 (124 relevés). Les corrections arrivées dans le fichier de décembre, avec une `date_saisie` plus récente, modifient des relevés de novembre et la ramènent à 222,05. Le chiffre de contrôle à retenir est celui d'après les trois dépôts.

## Questions

**Pourquoi l'empreinte plutôt que le nom ?** Le nom change quand l'opérateur renomme ou recopie le fichier. L'empreinte reconnaît le même contenu. Limite : la modification d'un seul octet (une correction, ou même un changement de fin de ligne) produit une nouvelle empreinte. Le fichier entier est alors rejoué. Les relevés valides restent idempotents grâce à l'upsert, mais les lignes de quarantaine du premier passage ne sont pas effacées : elles s'ajoutent. Il faudrait alors une clé de rejet `(empreinte, numero_ligne)` ou une reprise qui remplace la quarantaine de cette empreinte.

**Un fichier toutes les heures, plusieurs millions de lignes ?** On garderait le contrat (empreinte, transaction, upsert, quarantaine) mais plus le traitement ligne à ligne en Python. Chargement par `COPY` dans une table staging partitionnée par mois, transformations en SQL, médiane du seuil lue dans une table d'agrégats mensuels tenue à jour plutôt que recalculée sur tout l'historique. PostgreSQL tient encore des dizaines de millions de lignes sur la machine décrite pour l'exercice 2 ; au-delà, ou si les analystes interrogent l'historique en même temps que le chargement, on sépare l'analytique (réplica, ou moteur en colonnes) du chargement. Un bus de messages ne sert à rien tant que la source reste un fichier déposé.

**La règle peut-elle rejeter un vrai choc ?** Un choc commun à tous les marchés déplace la médiane et les prix restent dans l'intervalle. Un choc local, un seul marché au-delà de 3 fois la médiane du mois, part en quarantaine : c'est le cas d'une pénurie limitée à une ville, ou d'un prix de fête sur un seul point de vente. En production la ligne n'est pas détruite. Une revue hebdomadaire de `quarantaine.rejets` (motif `prix_aberrant`) permet de la promouvoir vers `core` avec un indicateur `choc_confirme`, et de l'exclure du prochain calcul de médiane pour ne pas élargir le seuil après coup. On peut aussi élargir le seuil sur un calendrier de soudure connu, plutôt que de désactiver le contrôle.

## Limites

- La table d'alias couvre les libellés de ces trois fichiers. Un libellé nouveau et non ambigu pour un humain, mais absent de la table, est rejeté.
- `DATE_REFERENCE` doit rester dans la fenêtre indiquée dans `.env` pour retrouver les 7 dates futures. Hors de cette fenêtre, seules les dates futures changent.
- Le premier motif gagne. Une ligne avec une date invalide et un prix négatif est comptée une seule fois, en `date_invalide`.
- Une version plus récente invalide ne remplace pas la version valide déjà en base, et ne l'efface pas. Sur ce jeu, aucun `releve_id` n'est à la fois en `core` et en quarantaine.
- Pas de partitionnement, pas d'outil de qualité déclaratif, pas de tableau de bord : le volume ne le justifie pas.

## Ce que font les vues

`core.v_prix_mensuels` : année, mois, région, produit, prix moyen, prix médian, nombre de relevés, et `variation_pct` du prix médian par rapport au mois précédent de la même région et du même produit (`LAG`).

`core.v_alertes_hausse` : les lignes de cette vue où `variation_pct > 15`.

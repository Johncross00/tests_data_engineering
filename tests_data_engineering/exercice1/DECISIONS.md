# Décisions — exercice 1

Pour chaque choix, l'option retenue, une alternative écartée, et pourquoi.

## 1. Trois schémas, journal dans `staging`

- **Retenu** : `staging` (lignes brutes + `ingestion_fichiers`), `core` (marchés, conversions, relevés validés, vues), `quarantaine` (rejets).
- **Écarté** : un schéma `ref` pour les référentiels et un schéma `meta` pour le journal.
- **Pourquoi** : le sujet demande ces trois schémas et place explicitement le référentiel des marchés et la table de conversion dans `core`. Le journal décrit les dépôts, pas les prix : il reste dans `staging`, sous le nom demandé `ingestion_fichiers`.

## 2. Empreinte SHA-256 du contenu

- **Retenu** : un fichier déjà chargé avec la même empreinte est ignoré, quel que soit son nom.
- **Écarté** : clé = nom du fichier, ou nom + date de modification.
- **Pourquoi** : un redépôt renommé est le cas demandé. Le nom et le `mtime` changent à la copie. Seul le contenu est stable.

## 3. Encodage et séparateur détectés, pas codés par fichier

- **Retenu** : UTF-8 (BOM inclus), et si le décodage strict échoue, Windows-1252. Le séparateur est le caractère le plus fréquent parmi `,` `;` tabulation et `|` sur la ligne d'en-tête.
- **Écarté** : `chardet`, ou une table `si octobre alors virgule`.
- **Pourquoi** : octobre est de l'UTF-8 à virgules, novembre le même avec BOM, décembre du Latin-1 à point-virgules. Une cascade de décodage ne cite aucun nom de fichier. `chardet` se trompe souvent entre ASCII, Windows-1252 et UTF-8 sur de courts extraits.

## 4. Alias explicites pour les libellés

- **Retenu** : table d'alias après suppression des accents et de la casse (`Mais`, `Maïs blanc`, `Petit mil`, `Niébé`, `Riz importe`, `Gari blanc`, `Tomate`, etc.).
- **Écarté** : égalité stricte avec les 10 libellés officiels, ou distance de Levenshtein.
- **Pourquoi** : les exports sont saisis librement et le sujet demande de rattacher chaque libellé au produit suivi. L'égalité stricte rejetterait la majorité des variantes. Le flou rapprocherait « mil » de « mais » ou « tomate » d'un autre libellé sans règle métier. Soja, arachide et manioc frais restent hors périmètre.

## 5. Le joker `*` ne s'applique pas à l'huile

- **Retenu** : la ligne `produit = *` sert aux produits vendus au poids. Un produit qui a déjà une unité de référence `l` (huile de palme) ne l'utilise pas.
- **Écarté** : appliquer `*` à tous les produits, y compris l'huile en kg.
- **Pourquoi** : le fichier de conversion le dit : `*` vaut pour les produits au poids. Convertir un kg d'huile en « XOF/kg » le mélangerait aux prix en XOF/litre.

## 6. Dates strictes, jour/mois à la française

- **Retenu** : `AAAA-MM-JJ`, `JJ/MM/AAAA`, et `6 nov. 2026`. Un 31 novembre ou un mois 13 est invalide, sans report au mois suivant. Une date postérieure à `DATE_REFERENCE` (fixée à `2026-12-31` dans `.env`) est future.
- **Écarté** : `dateutil` en mode permissif, ou `date.today()` sans variable.
- **Pourquoi** : `dateutil` transforme le 31 novembre en 1er décembre et rend le rejet dépendant d'une bibliothèque. `date.today()` change les chiffres si on relance le pipeline l'année suivante. Les seules dates futures du jeu sont en 2027 ; toute référence entre le 12 décembre 2026 et le 26 octobre 2027 donne le même résultat. La valeur est dans `.env`, pas dans le code.

## 7. Prix aberrants : hors de l'intervalle [médiane/3 ; médiane×3]

- **Retenu** : sur les prix déjà ramenés au kg ou au litre, par produit et par mois du relevé. Le mois doit compter au moins 5 prix. La médiane du seuil inclut les candidats du fichier et les prix déjà en `core` pour les autres `releve_id`.
- **Écarté** : 3 fois la médiane des écarts absolus (MAD), ou un z-score.
- **Pourquoi** : les erreurs de saisie du jeu sont des prix de sac (environ 100 fois le prix au kg). L'écart régional normal reste autour de ±20 %. Une MAD×3, très serrée ici (quelques dizaines de FCFA), rejetterait ces prix régionaux légitimes. Un choc qui déplace toute la distribution déplace la médiane et n'est pas rejeté ; un prix isolé au-delà de 3 fois la médiane part en quarantaine.

## 8. Doublons exacts, puis saisie la plus récente

- **Retenu** : dans un fichier, les copies intégrales d'une même ligne sont écartées sans motif de rejet. Pour un même `releve_id`, on ne valide que la `date_saisie` la plus récente. Une version plus récente déjà en base est mise à jour ; une version plus ancienne est ignorée. Le tout est confirmé par `ON CONFLICT ... WHERE date_saisie` plus récente.
- **Écarté** : tout doublon de `releve_id` en quarantaine, ou un UPSERT qui écrase même une saisie plus ancienne.
- **Pourquoi** : le sujet sépare la suppression des doublons exacts et la règle de la saisie la plus récente. Mettre l'ancienne version en quarantaine gonflerait les rejets avec des lignes qui ne font plus foi.

## 9. Un fichier = une transaction

- **Retenu** : staging, core, quarantaine et journal sont écrits puis validés ensemble. Une exception annule le fichier et arrête le processus avec un code de sortie 1.
- **Écarté** : un commit après chaque ligne, ou après chaque étape.
- **Pourquoi** : le sujet interdit un état partiel. Les fichiers déjà commités avant l'erreur restent : le dépôt est incrémental.

## 10. Montants en `Decimal`, une seule dépendance runtime

- **Retenu** : `Decimal` et `psycopg2` uniquement dans l'image.
- **Écarté** : `float`, pandas, SQLAlchemy.
- **Pourquoi** : les prix et le taux 655,957 ne tombent pas juste en binaire. Pandas n'apporte rien sur 3 200 lignes et alourdit l'image.

## 11. Pas de bus, pas de dbt, pas de Metabase

- **Retenu** : un processus Python et PostgreSQL, lancés par `docker compose up`.
- **Écarté** : Airflow, dbt, Great Expectations, partitionnement mensuel, Metabase.
- **Pourquoi** : le volume est de quelques milliers de lignes par mois. Ces outils ajouteraient de l'exploitation sans changer les chiffres. Le partitionnement deviendrait utile avec les fichiers horaires décrits dans la question 2 du README, pas sur ce jeu.

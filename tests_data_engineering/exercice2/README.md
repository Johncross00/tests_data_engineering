# Suivi des paiements e-services

Preuve de concept : le fichier de novembre 2026 est rejoué vers PostgreSQL, ramené à un seul schéma, dédoublonné, et exposé en indicateurs de 15 minutes et en alertes. Postgres et le traitement restent démarrés. Le simulateur s'arrête à la fin du fichier.

Le détail du choix d'architecture est dans [ARCHITECTURE.md](ARCHITECTURE.md). Les arbitrages sont dans [DECISIONS.md](DECISIONS.md).

## Démarrage

Prérequis : Docker avec Compose v2. Les trois fichiers de `donnees/exercice2_paiements_eservices/` sont déjà dans `data/`.

```bash
cd exercice2
cp .env.example .env          
docker compose up --build -d
docker compose logs -f simulateur traitement
```

Le port hôte de PostgreSQL est **5433** (l'exercice 1 occupe 5432). Les mots de passe viennent de `.env`.

Attendre la ligne `emission terminee`, puis une file vide :

```bash
docker compose exec -T postgres psql -U data_engineer -d paiements_eservices -c "SELECT count(*) AS encore_a_traiter FROM brut.messages WHERE traite_le IS NULL;"
```

Le résultat doit être 0. Contrôles :

```bash
docker compose exec -T postgres psql -U data_engineer -d paiements_eservices -f /controle.sql
```

Débit du rejeu (lignes par seconde ; `0` = sans pause) :

```bash
# PowerShell
$env:DEBIT=500; docker compose up -d simulateur
# bash
DEBIT=500 docker compose up -d simulateur
```

Pour tout reconstruire : `docker compose down -v` puis `docker compose up --build -d`.

## Schéma canonique

Une ligne valide devient un événement. L'horodatage est en UTC. Un horodatage sans fuseau est lu comme UTC. `occurredAt` numérique au-dessus de 10^10 est un epoch en millisecondes, sinon en secondes. Le montant est un entier de XOF : `2000` et `2000.00` sont acceptés, une partie décimale non nulle est rejetée.

| Canonique | v1 | v2 (`schema_version` = 2) |
| --- | --- | --- |
| `event_id` | `event_id` | `eventId` |
| `transaction_id` | `transaction_id` | `tx.id` |
| `type` | `PAIEMENT_INITIE` → INITIE, `PAIEMENT_REUSSI` → REUSSI, `PAIEMENT_ECHOUE` → ECHOUE, `PAIEMENT_REMBOURSE` → REMBOURSE | `payment.initiated`, `payment.succeeded`, `payment.failed`, `payment.refunded` |
| `horodatage` | `ts` : ISO-8601 avec `Z`, ou `AAAA-MM-JJ hh:mm:ss` | `occurredAt` : epoch millisecondes |
| `montant_xof` | `montant` | `tx.amount` |
| `service_code` | `service_code` | `service.code` |
| `canal` | `TMONEY`, `FLOOZ`, `CARTE` | `payment.provider` : `tmoney`, `flooz`, `visa` → CARTE |
| `region` | `region` (absente admise) | `geo.region` (nulle admise) |
| `motif_echec` | `motif_echec` | `failure.code` |

`payment.method` n'est pas repris : il répète le fournisseur (`mobile_money` ou `carte_bancaire`).

Motifs de rejet : `ligne_vide`, `json_invalide`, `json_non_objet`, `schema_inconnu`, `type_inconnu`, `canal_inconnu`, `horodatage_invalide`, `montant_invalide`, `devise_non_xof`, `champ_manquant`. La ligne brute reste dans `brut.messages`.

## Chiffres de contrôle

Produit par la commande `controle.sql` ci-dessus, une fois les 81 126 lignes traitées.

| Indicateur | Valeur |
| --- | --- |
| Messages reçus | 81 126 |
| Rejets | 323 |
| Doublons écartés | 2 353 |
| Événements canoniques | 78 450 |
| Transactions | 40 047 |

Les trois comptes se recoupent : 78 450 + 2 353 + 323 = 81 126. Les 2 353 doublons sont un second envoi du même `event_id`, au payload identique. Ils ne sont pas des rejets.

Rejets par motif : `json_invalide` 192, `ligne_vide` 71, `json_non_objet` 60 (la valeur JSON `null`).

Transactions par état final :

| État | Nombre |
| --- | --- |
| ECHOUE | 3 270 |
| INITIE | 2 030 |
| REMBOURSE | 386 |
| REUSSI | 34 361 |

Montant net encaissé : transactions à l'état REUSSI, au montant du succès, remboursements exclus.

| Canal | Transactions | Montant XOF |
| --- | --- | --- |
| CARTE | 5 219 | 43 278 000 |
| FLOOZ | 13 120 | 112 900 500 |
| TMONEY | 16 022 | 132 704 500 |
| **Total** | **34 361** | **288 883 000** |

Dans ce fichier, chaque remboursement porte le même montant que le succès qu'il annule. Retrancher les remboursements de la somme des succès donne le même net.

159 transactions ont un montant réussi différent du montant initié. Elles sont dans `core.v_montants_divergents`. Le montant initié est toujours le tarif de `services_ref`. L'écart observé est de 500 ou 1 000 XOF, en plus ou en moins. Ces transactions restent dans le net, au montant réellement encaissé : le sujet demande de les signaler, pas de les rejeter.

## Lecture des alertes

Règle : fenêtre de 15 minutes alignée sur l'heure UTC, en temps de l'événement, par canal. Une transaction compte une fois, par son issue REUSSI ou ECHOUE la plus tardive. Un remboursement ne compte pas comme un échec. Alerte si au moins 10 issues et un taux d'échec strictement supérieur à 40 %.

| Fenêtre UTC | Canal | Terminées | Échecs | Taux |
| --- | --- | --- | --- | --- |
| 2026-11-18 14:00 | FLOOZ | 12 | 8 | 0,6667 |
| 2026-11-18 14:15 | FLOOZ | 14 | 11 | 0,7857 |
| 2026-11-18 14:30 | FLOOZ | 19 | 12 | 0,6316 |
| 2026-11-18 15:00 | FLOOZ | 19 | 11 | 0,5789 |
| 2026-11-18 15:15 | FLOOZ | 20 | 13 | 0,6500 |
| 2026-11-24 11:00 | TMONEY | 14 | 6 | 0,4286 |

Le 18 novembre, de 14:00 à 15:15 UTC, Flooz perd les paiements par timeout opérateur : les échecs de ces cinq fenêtres sont tous `TIMEOUT_OPERATEUR`. La fenêtre 14:45 est à 6 échecs sur 6, encore en timeout, mais elle n'alerte pas : la règle exige 10 transactions terminées. À 15:30 il ne reste qu'un timeout sur 10. C'est une panne Flooz d'environ une heure et demie, pas un problème de service administratif.

Le 24 novembre à 11:00, TMoney passe juste au-dessus du seuil (6 échecs sur 14, dont 4 timeouts et 2 soldes insuffisants). La fenêtre 10:15 est à 3 échecs sur 5 : le taux est haut, le volume non. Ce n'est pas le même incident que le 18.

Sur le mois, 3 270 paiements échouent pour 38 017 qui ont une issue (succès, y compris ceux remboursés ensuite, ou échec), soit environ 8,6 %. Le seuil de 40 % isole des pics.

Les événements en retard (heure métier antérieure au maximum déjà vu dans l'ordre du fichier) mettent à jour la fenêtre de leur horodatage. Il y en a 12 318, le plus en retard de 5 h 59 min. `core.v_desordre` les compte. Le délai de traitement, lui, est `core.v_retard_traitement` : c'est le temps entre l'insertion du message et l'écriture canonique. La cible de 5 minutes porte sur ce délai, pas sur l'heure métier d'un événement livré des heures après coup.

## Reprise après arrêt

`docker compose kill` laisse le conteneur arrêté (code 137). On le relance. Le lot en cours a été annulé par PostgreSQL. Pour le montrer :

```bash
python scripts/reprise.py
```

Le script charge le fichier, enregistre `controle.sql`, détruit le volume, relance, tue le traitement au milieu du flux (`SIGKILL`), attend la reprise, et compare les deux sorties. Les chiffres métier doivent être identiques. `core.v_retard_traitement` n'en fait pas partie : il dépend de l'horloge.

À la main, pendant un rejeu :

```bash
docker compose kill -s KILL traitement
docker compose start traitement
```

## Rapprochement TMoney

Bonus. Le relevé est le journal des opérations que l'opérateur déclare réussies. `core.v_ecarts_tmoney` classe chaque ligne, plus les succès plateforme absents du relevé.

| Catégorie | Nombre | Lecture |
| --- | --- | --- |
| concordant | 15 937 | même transaction, même montant, toujours réussie chez nous |
| rembourse_ensuite | 185 | même montant, puis remboursée : le relevé n'a pas l'annulation |
| montant_different | 6 | des deux côtés, montants différents |
| declare_reussi_mais_non_abouti | 9 | sur le relevé, échouée chez nous |
| absent_plateforme | 4 | sur le relevé, inconnue du flux |
| succes_absent_du_releve | 81 | succès TMoney chez nous, absents du relevé (80 encore réussies, 1 remboursée) |

Les cinq premières catégories partitionnent les 16 141 lignes du relevé.

## Limites

- Un seul PostgreSQL. Le palier suivant est décrit dans ARCHITECTURE.md.
- La rétention de cinq ans n'est pas partitionnée : le mois de novembre tient dans une table.
- Le simulateur rejoue un fichier. En production, l'API de paiement insérerait dans `brut.messages` de la même façon.
- Une alerte de fenêtre fixe rate une panne à 100 % si la fenêtre a moins de 10 transactions (Flooz, 18 novembre 14:45).
- Un message qui fait échouer le lot bloque la file jusqu'à correction. Il n'est pas mis de côté en silence.
- Pas d'envoi d'alerte (message, appel). La liste est la vue `core.v_alertes`.

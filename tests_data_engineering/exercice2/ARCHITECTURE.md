# Architecture — paiements des e-services

Preuve de concept pour une équipe de deux personnes, sur un serveur du centre de données national (logiciels libres, 8 vCPU, 32 Go). Le flux réel fera environ 80 000 événements par mois, puis environ 4 millions par mois en 2028, avec des pointes à 300 événements par seconde.

## Composants

```text
fichier JSONL
    simulateur  (débit plafonné, reprise par numéro de ligne)
        |
        |  INSERT de la ligne telle quelle, même illisible
        v
brut.messages          journal conservé, file de travail
brut.progression       dernière ligne confirmée
        |
        |  worker, lots de 500, une transaction par lot
        v
rejets.messages        motif, la ligne brute reste dans brut.messages
core.doublons          même event_id déjà vu
core.evenements        un événement canonique (clé event_id)
        |
        +-- v_transactions, v_montants_divergents, v_net_encaisse
        +-- v_indicateurs_15min     canal × service × 15 min
        +-- v_alertes               canal × 15 min, règle B2
        +-- v_rapprochement_tmoney  bonus opérateur

core.services et core.releve_tmoney sont chargés au premier démarrage.
```

Le simulateur est le banc de test. En production, l'API de paiement écrirait dans `brut.messages` avec la même forme : une ligne, un commit. Le worker ne connaît pas le fichier.

| Composant | Rôle | Besoin |
| --- | --- | --- |
| `brut.messages` | entrée durable, rejouable | B3, B5, B6 |
| worker | canonique, rejets, doublons | B3, B4, B6 |
| vues d'état et de net | transaction consultable, écarts de montant | B4 |
| vues 15 min et alertes | encaissements et dégradation de canal | B1, B2 |
| `core.services` | tarif de référence, pour lire les écarts | B4 |
| relevé TMoney | contrôle opérateur, hors du flux | bonus |

PostgreSQL est à la fois le journal, le moteur de calcul et la base consultée. Il n'y a pas d'autre processus à exploiter que le worker. S'il sort tout seul, Docker le relance (`restart: unless-stopped`). Un `docker compose kill` est un arrêt demandé : le conteneur reste arrêté, et `docker compose start traitement` le relance. Dans les deux cas le lot non commité est annulé.

## Garantie de livraison

Deux frontières, toutes les deux dans une transaction SQL.

1. **Émission.** Le simulateur insère un lot de lignes et avance `brut.progression` dans le même commit. Un crash avant le commit ne laisse aucune de ces lignes. Au redémarrage, il reprend à la dernière ligne confirmée. Un crash après le commit ne les réémet pas. Les lignes illisibles ne sont donc pas comptées deux fois.

2. **Traitement.** Le worker verrouille un lot (`FOR UPDATE SKIP LOCKED`), écrit l'événement, le rejet ou le doublon, et pose `traite_le`. Un `SIGKILL` coupe la connexion : PostgreSQL annule le lot. Ces messages restent non traités et seront repris. Un lot commité ne revient pas dans la sélection.

La clé primaire `event_id` est le second verrou. Elle couvre un double envoi réel (le fichier en contient 2 353) et un éventuel double traitement. `message_id` est unique dans `core.evenements`, `core.doublons` et `rejets.messages` : une ligne brute ne produit qu'une issue.

Les vues ne stockent rien. Elles relisent `core.evenements`. Il n'existe pas de compteur qui pourrait être incrémenté deux fois.

On obtient un **effet exactement une fois** de bout en bout sur les événements, les rejets, les états et les alertes. La lecture de la file, elle, est au moins une fois : le worker peut prendre un message, mourir, et le reprendre. L'effet n'est appliqué qu'au commit.

L'ordre de traitement est l'ordre d'arrivée (`id`), qui est l'ordre du fichier. L'état métier n'en dépend pas : il est recalculé depuis l'ensemble des événements de la transaction.

## Schéma canonique et désordre

La correspondance v1 / v2 est dans le README. Le worker n'écrit que des champs canoniques. Les vues ne réinterprètent pas le JSON.

L'état courant ne suit pas l'ordre du fichier. Un remboursement présent, même arrivé avant le succès, donne l'état REMBOURSE. Sans remboursement, l'issue est le succès ou l'échec à l'horodatage le plus tardif. Le reste reste INITIE. Le montant comparé au tarif est celui de l'initiation et celui du succès : s'ils diffèrent, `v_montants_divergents` le montre, et le net garde le montant réussi.

Les fenêtres sont des tranches de 15 minutes d'horloge UTC, sur l'horodatage de l'événement. Un événement qui arrive des heures après son fait entre dans la tranche de ce fait. On ne ferme pas la tranche avec un watermark : le rejeu d'un mois doit donner la même alerte que le traitement au fil de l'eau une fois tous les messages reçus. `v_desordre` mesure ce retard d'arrivée. `v_retard_traitement` mesure le délai entre l'insert et le commit canonique, qui est le délai des besoins B1 et B2.

L'alerte est par canal, pas par service : la règle parle d'une dégradation de canal. Les indicateurs d'encaissement, eux, sont croisés canal × service, parce que le besoin B1 demande les deux découpages. Une transaction n'est comptée qu'une fois dans l'alerte, par son issue de paiement. Le remboursement n'est pas un échec de canal.

## Ce qui se passe en panne

| Panne | Conséquence |
| --- | --- |
| Worker tué pendant un lot | Lot annulé, reprise au redémarrage, chiffres inchangés |
| Worker tué entre deux lots | Les lots commités restent, la suite reprend |
| Simulateur tué | Reprise au dernier numéro de ligne commité |
| PostgreSQL arrêté | Émission et traitement s'arrêtent. Au retour, le journal est celui du dernier commit. Rien n'est à reconcilier à la main |
| Disque plein | Les commits échouent, le processus sort, Docker le relance, la file attend. Pas de perte silencieuse |

Il n'y a pas de bascule à chaud. Une panne de la machine interrompt le service le temps du redémarrage. Pour cette équipe et ce volume, c'est le compromis retenu : une sauvegarde `pg_dump` (ou un base backup) suffit. Le script `scripts/reprise.py` tue le worker en plein flux et compare les contrôles à un passage sans incident.

## Alternative écartée

**Kafka + consumer + PostgreSQL, éventuellement Flink pour les fenêtres.**

| Critère | PostgreSQL seul | Kafka + consumer (+ Flink) |
| --- | --- | --- |
| B1, délais de quelques secondes à 300 evt/s | Oui, insert et vue | Oui |
| B2, alerte sur 15 minutes | Vue `date_bin` | Fenêtres du moteur de flux, à coder et à opérer |
| B3, crash | Transaction SQL | Offset à commettre avec l'écriture, sinon double compte ou trou |
| B4, état malgré le désordre | Vue sur les événements | État externalisé de toute façon, souvent encore dans PostgreSQL |
| B5, brut 5 ans rejouable | La table est le journal | Le log Kafka, dont la rétention longue se gère à part, plus la base |
| B6, illisibles | Table de rejets, ligne brute conservée | Topic mort, second endroit à surveiller |
| Exploitation à deux | Une base, un conteneur, `pg_dump` | Broker, partitions, consumer group, lag, et la base |
| Ressources du PoC | Une instance, une fraction de 8 vCPU | Plusieurs JVM ou processus, plus de RAM pour le même flux |
| Pointe 2028 à 300 evt/s | Dans la zone confortable d'un PostgreSQL | Confortable aussi, pour un coût d'exploitation plus haut |
| Plusieurs consommateurs du brut | Il faut lire la table | C'est le point fort du log |

L'alternative devient le bon choix quand le brut a plusieurs lecteurs indépendants (comptabilité, fraude, notification) qui ne doivent pas se gêner, ou quand le débit soutenu dépasse ce qu'une instance sait ingérer. Elle n'est pas le bon choix pour faire calculer une fenêtre de 15 minutes : SQL le fait, et le résultat se rejoue.

Une troisième option, tout garder en mémoire ou dans un fichier, ne survit pas à un crash et ne fournit pas les cinq ans. Elle est écartée d'office.

## À partir de quand changer

Rester sur cette forme tant que :

- le débit soutenu reste sous environ 2 000 événements par seconde sur la machine cible (la pointe demandée est 300) ;
- un seul consommateur met à jour l'état ;
- l'équipe n'a pas à tenir un cluster.

Changer en deux temps, pas d'un coup.

1. **Vers 2028, avant Kafka.** Partitionner `brut.messages` et `core.evenements` par mois. Cinq ans à 4 millions d'événements par mois font de l'ordre de 240 millions de lignes brutes. À quelques centaines d'octets la ligne, le brut se compte en dizaines à une ou deux centaines de gigaoctets : un disque et des partitions, pas un nouveau système. Purger au-delà de cinq ans devient un `DROP` de partition.

2. **Le jour où le log a plusieurs consommateurs, ou si le débit soutenu dépasse l'instance.** Remplacer `brut.messages` par un log (Kafka ou Redpanda). Garder le schéma canonique, la clé `event_id` et les vues PostgreSQL. Le consumer commite l'offset dans la même transaction que l'insert canonique, sinon la garantie B3 se perd. Flink n'est utile que si les fenêtres ne tiennent plus dans une requête, ce qui n'est pas le cas à 300 événements par seconde.

Le worker qui tombe sur un message qu'il ne sait pas traiter s'arrête au lieu de le classer « erreur interne » et de continuer. Deux personnes peuvent corriger et relancer. Avaler le message serait une perte, ce que B6 interdit.

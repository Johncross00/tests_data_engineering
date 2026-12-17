# Décisions — exercice 2

Pour chaque choix, l'option retenue, une alternative écartée, et pourquoi.

## 1. PostgreSQL seul

- **Retenu** : un PostgreSQL 16. Il reçoit le flux, garde le brut, porte le canonique et calcule les vues.
- **Écarté** : Kafka (ou Redpanda) plus un worker, avec Flink ou un équivalent pour les fenêtres.
- **Pourquoi** : 80 000 événements par mois, et 300 par seconde en pointe en 2028, tiennent dans une base que deux personnes savent sauvegarder et redémarrer. Un broker ajoute un cluster, des offsets et un second stockage pour un gain que le volume ne demande pas. Le palier où il faudrait changer est dans ARCHITECTURE.md.

## 2. La table `brut.messages` est à la fois le journal et la file

- **Retenu** : le simulateur insère la ligne brute. Le worker prend les lignes non marquées, par `id`, avec `FOR UPDATE SKIP LOCKED`.
- **Écarté** : Redis, ou un `LISTEN/NOTIFY` comme seule file.
- **Pourquoi** : la conservation de cinq ans et le rejeu (B5) demandent déjà un journal durable. Une seconde file serait un deuxième endroit où perdre un message. `NOTIFY` accélère le réveil, il ne remplace pas le journal. Le worker poll toutes les secondes : à ce volume, le délai reste très en dessous de cinq minutes.

## 3. Effet exactement une fois, par la transaction et par `event_id`

- **Retenu** : chaque lot du worker (inserts canoniques, rejets, doublons, marque `traite_le`) est une transaction. La clé primaire est `event_id`. Le simulateur commite les lignes avec le numéro de ligne déjà émis.
- **Écarté** : un agrégat en mémoire, ou un commit par événement sans clé.
- **Pourquoi** : un `SIGKILL` annule le lot en cours. Au redémarrage, ces messages sont repris. Un message déjà commité n'est plus sélectionné. Si la même ligne était néanmoins présentée deux fois, `event_id` empêcherait un second événement. Le simulateur, lui, ne réémet pas un lot commité. La livraison vers la table est au moins une fois. L'effet sur les chiffres est une fois.

## 4. États, fenêtres et alertes en vues

- **Retenu** : `core.v_transactions`, `core.v_indicateurs_15min` et `core.v_alertes` sont calculées depuis `core.evenements`.
- **Écarté** : des compteurs incrémentaux tenus par le worker.
- **Pourquoi** : un compteur incrémental peut dériver si un lot est rejoué ou si un événement en retard arrive dans une fenêtre déjà « fermée ». Une vue est une fonction des événements. Elle reste juste après un crash, et un rejeu complet (B5) donne le même résultat sans second code de calcul.

## 5. Fenêtres de 15 minutes alignées sur l'heure UTC

- **Retenu** : `date_bin('15 minutes', horodatage, '2026-11-01 00:00+00')`, par canal pour l'alerte, par canal et par service pour les indicateurs.
- **Écarté** : une fenêtre glissante, ou des fenêtres en temps de traitement.
- **Pourquoi** : le sujet demande des fenêtres en temps de l'événement, et une liste d'alertes comparable à une référence. Une fenêtre glissante dépend du pas choisi : la liste n'est plus unique. Le temps de traitement mélangerait une panne de 14 h avec les événements qui arrivent à 18 h.

## 6. Un événement en retard corrige sa fenêtre

- **Retenu** : il est écrit avec son horodatage métier. La vue de cette tranche change. Rien n'est écarté passé un watermark.
- **Écarté** : ignorer ce qui a plus de 15 minutes de retard, ou l'affecter à la fenêtre « maintenant ».
- **Pourquoi** : le fichier arrive dans le désordre, parfois de plusieurs heures. Écarter ces lignes fausserait le mois et rendrait le rejeu d'audit différent du temps réel. La cible de cinq minutes est le délai entre la réception et la mise à jour, pas l'heure à laquelle le fait s'est produit.

## 7. L'état suit l'heure métier, et le remboursement gagne

- **Retenu** : s'il existe un REMBOURSE, l'état est REMBOURSE. Sinon l'issue est le REUSSI ou l'ECHOUE le plus tardif (`event_id` en départage). Sinon INITIE.
- **Écarté** : le dernier événement arrivé dans le fichier, ou le rang fixe REUSSI > ECHOUE sans regarder l'heure.
- **Pourquoi** : le sujet demande un état juste quel que soit l'ordre d'arrivée. L'arrivée est l'ordre du fichier, pas l'ordre des faits. Dans ce mois, aucune transaction n'a à la fois un succès et un échec, et tout remboursement a un succès du même montant. La règle reste définie pour le cas contraire.

## 8. Le net est le montant réussi des transactions encore réussies

- **Retenu** : somme de `montant_reussi` là où l'état final est REUSSI. Un écart avec le montant initié est signalé, pas rejeté.
- **Écarté** : sommer le montant initié, ou rejeter les 159 écarts.
- **Pourquoi** : l'encaissement est ce que le paiement réussi a pris. Le montant initié est le tarif du référentiel. Les 159 écarts font 500 ou 1 000 XOF, dans les deux sens : ce sont des anomalies à montrer, pas des lignes illisibles. « Hors remboursées » retire la transaction remboursée, ce qui ici équivaut à soustraire le montant du remboursement.

## 9. Le premier `event_id` est gardé

- **Retenu** : le second message avec le même `event_id` va dans `core.doublons`. On compare les champs canoniques (`identique`).
- **Écarté** : écraser avec le second message, ou compter le doublon comme un rejet.
- **Pourquoi** : le sujet sépare les doublons et les messages non conformes. Dans ce fichier les 2 353 seconds envois sont identiques, donc l'ordre « le premier gagne » ne change aucun montant. Le flag `identique` reste là si un futur doublon diverge.

## 10. Région absente acceptée, devise et montant stricts

- **Retenu** : une région nulle n'est pas un rejet. Une devise autre que XOF, un montant non entier ou négatif, un canal inconnu, un JSON illisible, le sont.
- **Écarté** : rejeter toute ligne sans région, ou accepter un montant à décimales.
- **Pourquoi** : le schéma canonique prévoit une région, il ne dit pas qu'elle est obligatoire. 3 239 transactions ont une région sur un événement et pas sur l'autre : on garde la valeur non nulle. Le montant, lui, doit être un entier de XOF. `2000.00` l'est. `2000.50` ne l'est pas.

## 11. `visa` devient CARTE

- **Retenu** : le vocabulaire de canal est celui de la v1 : TMONEY, FLOOZ, CARTE.
- **Écarté** : garder `visa` et renommer le CARTE de la v1 en VISA.
- **Pourquoi** : les deux formats parlent du même canal carte. La v1 le nomme déjà CARTE. `payment.method` (`carte_bancaire` ou `mobile_money`) ne fait que confirmer le fournisseur.

## 12. Reprise du fichier par numéro de ligne

- **Retenu** : `brut.progression` est mis à jour dans la même transaction que l'insert du lot.
- **Écarté** : relire tout le fichier à chaque démarrage du simulateur et s'en remettre uniquement au dédoublonnage.
- **Pourquoi** : un second passage des lignes illisibles les compterait deux fois dans les rejets. Les événements valides seraient, eux, absorbés par `event_id`. Il faut les deux : la progression protège les rejets, la clé protège les chiffres.

## 13. Catégories d'écart TMoney explicites

- **Retenu** : une vue qui classe chaque ligne du relevé, et une catégorie à part pour les succès TMoney absents du relevé.
- **Écarté** : un simple `FULL OUTER JOIN` sans nommer les cas, ou traiter le relevé comme une seconde source d'événements à ingérer dans `core.evenements`.
- **Pourquoi** : le relevé n'est pas le flux. C'est la déclaration de l'opérateur sur des paiements qu'il croit réussis. L'y mélanger créerait des succès que la plateforme n'a pas émis. Les catégories séparent l'accord, le remboursement ignoré par l'opérateur, le montant différent, l'échec contredit et l'absence de chaque côté.

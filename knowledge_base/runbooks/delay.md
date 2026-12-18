---
id: RB-NET-DELAY
titre: Latence réseau anormale
famille: réseau
faute: delay
---
# Runbook : latence réseau anormale

## Symptômes
- Latence p90 du service fautif en forte hausse alors que son CPU et sa mémoire restent normaux.
- Les services qui l'appellent voient aussi leur latence augmenter (propagation en amont).
- Difficile à distinguer d'une perte de paquets avec les seules métriques applicatives : les deux pannes augmentent la latence.

## Vérifications
1. Latence réseau entre pods (ping, traces distribuées) : où se situe le temps perdu ?
2. Politique réseau, maillage de services (sidecar Istio/Envoy), règles `tc` ajoutées.
3. Retransmissions TCP : en hausse, elles orientent vers une perte de paquets.

## Actions immédiates
- Retirer la règle ou le composant qui ajoute du délai ; redéployer le pod sur un autre nœud.
- Augmenter les délais d'expiration côté appelant pour éviter les erreurs en cascade.

## Actions de fond
- Disjoncteurs (circuit breakers) et délais d'expiration cohérents entre services.
- Supervision réseau par lien (latence, retransmissions) en plus des métriques applicatives.

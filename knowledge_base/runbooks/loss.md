---
id: RB-NET-LOSS
titre: Perte de paquets réseau
famille: réseau
faute: loss
---
# Runbook : perte de paquets réseau

## Symptômes
- Latence p90 en hausse irrégulière (retransmissions), parfois erreurs ou expirations côté appelants.
- CPU et mémoire du service fautif normaux ; la panne ressemble à une latence réseau.

## Vérifications
1. Retransmissions TCP et paquets perdus sur l'interface du pod et du nœud.
2. Erreurs ou expirations dans les journaux des services appelants.
3. Matériel ou overlay réseau (CNI) du nœud concerné.

## Actions immédiates
- Déplacer le pod vers un autre nœud ; vérifier l'interface réseau du nœud.
- Activer des nouvelles tentatives (retries) avec délai croissant côté appelant.

## Actions de fond
- Alerte sur le taux de retransmission ; tests de chaos réguliers sur la tolérance à la perte.

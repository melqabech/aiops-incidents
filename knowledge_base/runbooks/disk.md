---
id: RB-DISK
titre: Saturation des entrées-sorties disque
famille: ressources
faute: disk
---
# Runbook : saturation des entrées-sorties disque

## Symptômes
- `<service>_diskio` en forte hausse quand cet indicateur existe ; sinon, hausse du CPU (temps d'attente I/O) et de la latence du service.
- Ressemble souvent à une saturation CPU : sans indicateur disque, les deux pannes sont difficiles à distinguer.

## Vérifications
1. Débit et attente disque du nœud et du conteneur (iowait, blkio).
2. Tâche lourde concurrente : sauvegarde, compaction de base, écriture massive de journaux.
3. Espace disque restant et quotas du volume.

## Actions immédiates
- Suspendre la tâche concurrente ou la déplacer hors des heures de pointe.
- Déplacer le pod vers un nœud moins chargé.

## Actions de fond
- Séparer les volumes (journaux, données) ; limiter le débit des tâches de maintenance.
- Exporter systématiquement un indicateur disque par service (absent des premières versions de la supervision).

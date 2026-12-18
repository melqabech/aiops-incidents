---
id: RB-MEM
titre: Fuite ou saturation mémoire
famille: ressources
faute: mem
---
# Runbook : fuite ou saturation mémoire

## Symptômes
- `<service>_mem` augmente de façon continue (rampe) ou par paliers après l'incident ; c'est l'indicateur le plus spécifique de cette panne.
- Latence en hausse quand le ramasse-miettes travaille ; redémarrages du pod (OOMKilled) si la limite est atteinte.

## Vérifications
1. Pente de la mémoire : une rampe régulière évoque une fuite, un palier brutal une allocation massive.
2. Événements Kubernetes : OOMKilled, redémarrages, évictions.
3. Journaux du service : erreurs d'allocation, `OutOfMemoryError`, pauses longues du GC.

## Actions immédiates
- Redémarrer le pod pour libérer la mémoire (soulagement temporaire).
- Augmenter la limite mémoire si la marge est trop faible ; réduire le trafic vers le pod.

## Actions de fond
- Capture de tas (heap dump) et analyse des objets retenus ; corriger la fuite.
- Alerte sur la pente de la mémoire, pas seulement sur un seuil absolu.

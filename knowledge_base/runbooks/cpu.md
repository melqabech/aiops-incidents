---
id: RB-CPU
titre: Saturation CPU d'un service
famille: ressources
faute: cpu
---
# Runbook : saturation CPU d'un service

## Symptômes
- Hausse nette et durable de `<service>_cpu` sur le service fautif, souvent avant tout autre signal.
- Latence p90 du service fautif en hausse ; propagation possible vers les services qui l'appellent (frontend, passerelle).
- Le trafic (`workload`) reste stable : ce n'est pas une hausse de charge mais un manque de capacité.

## Vérifications
1. Comparer le CPU du service à sa limite (requests/limits Kubernetes) : un pod bridé (throttling) dégrade la latence sans atteindre 100 %.
2. Vérifier si un processus parasite tourne dans le conteneur (stress, boucle, ramasse-miettes Java).
3. Vérifier que la hausse n'est pas expliquée par une hausse du `workload` ; si oui, voir le runbook « montée en charge ».

## Actions immédiates
- Redémarrer le pod fautif ou le retirer du service (cordon) s'il est seul en cause.
- Augmenter temporairement le nombre de réplicas (HPA) ou la limite CPU.

## Actions de fond
- Profiler le service (profils CPU, flame graph) et corriger la régression.
- Ajouter une alerte sur le throttling CPU et un objectif de capacité par service.

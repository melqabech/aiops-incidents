---
id: RB-CODE
titre: Faute dans le code applicatif
famille: code
faute: f1, f2, f3, f4, f5
---
# Runbook : faute dans le code applicatif

## Symptômes
- Les ressources (CPU, mémoire, réseau) restent souvent normales : la panne se voit dans les **journaux** et les codes de réponse.
- Exceptions nouvelles (stack traces), réponses HTTP 4xx/5xx en hausse, erreurs gRPC, redémarrage de l'application.
- Familles de fautes injectées dans le benchmark : valeur de paramètre incorrecte, paramètre manquant, appel de fonction manquant, valeur de retour incorrecte, gestion d'exception manquante.

## Vérifications
1. Modèles de journaux apparus après l'incident (absents avant) dans le service suspect : exception, message d'erreur, arrêt du serveur.
2. Codes de réponse des traces et du frontend (500, 404, `method not supported`).
3. Dernier déploiement du service : une version récente est le suspect principal.

## Actions immédiates
- Revenir à la version précédente (rollback) du service fautif.
- Si le rollback est impossible : désactiver la fonctionnalité (feature flag) ou renvoyer une réponse dégradée.

## Actions de fond
- Test de non-régression reproduisant l'erreur ; revue du code modifié.
- Alerte sur l'apparition de nouveaux modèles de journaux d'erreur.

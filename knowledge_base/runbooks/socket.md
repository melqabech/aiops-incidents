---
id: RB-SOCKET
titre: Épuisement des sockets ou des connexions
famille: connexions
faute: socket
---
# Runbook : épuisement des sockets

## Symptômes
- `<service>_socket` (nombre de sockets ouverts) en forte hausse sur le service fautif.
- Erreurs de connexion refusée ou d'expiration chez les appelants ; latence en hausse.

## Vérifications
1. Nombre de connexions ouvertes et état (TIME_WAIT, CLOSE_WAIT) ; limite de descripteurs de fichiers.
2. Pools de connexions (base, HTTP) mal fermés ou mal dimensionnés.
3. Journaux : « too many open files », « connection refused ».

## Actions immédiates
- Redémarrer le pod pour libérer les connexions ; augmenter temporairement la limite de descripteurs.

## Actions de fond
- Corriger la fermeture des connexions ; dimensionner les pools ; alerte sur les sockets ouverts.

> Évaluation : vrai service `adservice` (code) ; modèle statistique `adservice` ; agent `adservice` (code).

# Post-mortem automatique : incident re3ob_adservice_f3_1

- **Système** : Online Boutique
- **Début détecté** : t0 = 1731903960 (horodatage Unix)
- **Cause probable** : `adservice`, faute de code applicatif (confiance 0.99)

## Raisonnement
Les journaux montrent une augmentation significative des erreurs (4 -> 1770) et des volumes de requêtes (1807 -> 49), associée à une hausse du CPU (11.6 -> 442). Ces symptômes sont caractéristiques d'une panne de code, avec une forte augmentation des erreurs et une surcharge du CPU, sans signes de saturation mémoire.

## Candidats (modèle statistique)
1. `adservice` : mémoire en baisse (z médian -1852.0, pic 9379, apparu à 0 % de la fenêtre); sockets ouverts en hausse (z médian +0.0, pic 100, apparu à 5 % de la fenêtre); CPU en hausse (z médian +11.6, pic 442, apparu à 0 % de la fenêtre)
2. `emailservice` : mémoire en hausse (z médian +3.5, pic 6, apparu à 43 % de la fenêtre); CPU en hausse (z médian +0.2, pic 6, apparu à 62 % de la fenêtre); charge (requêtes) en hausse (z médian +0.0, pic 3, apparu à 100 % de la fenêtre)
3. `recommendationservice` : mémoire en hausse (z médian +2.2, pic 3, apparu à 100 % de la fenêtre); CPU en hausse (z médian +0.3, pic 4, apparu à 19 % de la fenêtre); latence en hausse (z médian +0.2, pic 35, apparu à 3 % de la fenêtre)
4. `paymentservice` : CPU en hausse (z médian +0.2, pic 5, apparu à 69 % de la fenêtre); mémoire en hausse (z médian +1.3, pic 3, apparu à 100 % de la fenêtre); charge (requêtes) en baisse (z médian -0.3, pic 3, apparu à 100 % de la fenêtre)
5. `frontend` : latence en hausse (z médian +0.2, pic 6, apparu à 3 % de la fenêtre); mémoire en baisse (z médian -0.1, pic 3, apparu à 100 % de la fenêtre); erreurs en hausse (z médian +0.0, pic 2, apparu à 100 % de la fenêtre)

## Journaux
- `frontend` : erreurs 0 → 1770 ; ex. failed to retrieve ads
- `adservice` : erreurs 0 → 4 ; ex. *** shutting down gRPC ads server since JVM is shutting down | *** server shut down
- `emailservice` : erreurs 0 → 0 ; ex. A request to send order confirmation email to gonzalezjessica@example.net has been received. | A request to send order confirmation email to garzacrystal@example.com has been received.

## Actions recommandées
- Redémarrer le pod adservice pour soulager la surcharge du CPU.
- Analyser les logs pour identifier les erreurs spécifiques et corriger le code.
- Appliquer un rollback vers une version précédente si possible.

## Sources
- [RB-CODE#0] Faute dans le code applicatif : Symptômes
- [RB-CODE#2] Faute dans le code applicatif : Actions immédiates
- [RB-MEM#0] Fuite ou saturation mémoire : Symptômes
- [RB-MEM#2] Fuite ou saturation mémoire : Actions immédiates
- [ARCH-OB#0] Architecture Online Boutique : Online Boutique (démonstration microservices de Google Cloud, 11 services)
- [INC-re3ob_cartservice_f1_2] Incident re3ob_cartservice_f1_2
- [INC-re3ob_adservice_f4_1] Incident re3ob_adservice_f4_1
- [INC-re2ob_checkoutservice_socket_2] Incident re2ob_checkoutservice_socket_2
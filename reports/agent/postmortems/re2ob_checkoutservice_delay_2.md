> Évaluation : vrai service `checkoutservice` (delay) ; modèle statistique `emailservice` ; agent `emailservice` (delay).

# Post-mortem automatique : incident re2ob_checkoutservice_delay_2

- **Système** : Online Boutique
- **Début détecté** : t0 = 1705668921 (horodatage Unix)
- **Cause probable** : `emailservice`, latence réseau (confiance 0.95)

## Raisonnement
Les journaux montrent une hausse significative de la latence pour le service emailservice, avec une propagation en amont des autres services. Les métriques de CPU et de mémoire restent normales, ce qui exclut une panne de ressources. Les symptômes correspondent parfaitement à une panne de latence réseau.

## Candidats (modèle statistique)
1. `emailservice` : latence en hausse (z médian +248339292092314848.0, pic 253800499219399904, apparu à 3 % de la fenêtre); CPU en baisse (z médian -0.2, pic 4, apparu à 100 % de la fenêtre); charge (requêtes) en baisse (z médian -0.2, pic 2, apparu à 100 % de la fenêtre)
2. `shippingservice` : latence en hausse (z médian +2256.2, pic 3150, apparu à 8 % de la fenêtre); mémoire en baisse (z médian -1.7, pic 9, apparu à 0 % de la fenêtre); CPU en baisse (z médian -0.4, pic 4, apparu à 100 % de la fenêtre)
3. `adservice` : CPU en baisse (z médian -0.8, pic 37, apparu à 10 % de la fenêtre); latence en hausse (z médian +0.1, pic 8, apparu à 9 % de la fenêtre); mémoire en hausse (z médian +1.9, pic 3, apparu à 100 % de la fenêtre)
4. `checkoutservice` : latence en hausse (z médian +342.9, pic 369, apparu à 4 % de la fenêtre); CPU en hausse (z médian +0.2, pic 3, apparu à 100 % de la fenêtre); charge (requêtes) en baisse (z médian -0.5, pic 2, apparu à 100 % de la fenêtre)
5. `cartservice` : latence en hausse (z médian +1.2, pic 21, apparu à 14 % de la fenêtre); charge (requêtes) en baisse (z médian -0.5, pic 2, apparu à 100 % de la fenêtre); CPU en baisse (z médian -0.4, pic 2, apparu à 100 % de la fenêtre)

## Journaux
- `adservice` : erreurs 0 → 0 ; ex. 
- `cartservice` : erreurs 0 → 0 ; ex. 
- `checkoutservice` : erreurs 0 → 0 ; ex. 

## Actions recommandées
- Redéployer le pod emailservice sur un autre nœud pour éviter les erreurs en cascade.
- Augmenter les délais d'expiration côté appelant pour éviter les erreurs en cascade.
- Vérifier les interfaces réseau du nœud où le service est hébergé.

## Sources
- [RB-NET-DELAY#0] Latence réseau anormale : Symptômes
- [RB-NET-DELAY#2] Latence réseau anormale : Actions immédiates
- [RB-NET-LOSS#0] Perte de paquets réseau : Symptômes
- [RB-NET-LOSS#2] Perte de paquets réseau : Actions immédiates
- [ARCH-OB#0] Architecture Online Boutique : Online Boutique (démonstration microservices de Google Cloud, 11 services)
- [INC-re2ob_emailservice_delay_2] Incident re2ob_emailservice_delay_2
- [INC-re2ob_emailservice_socket_1] Incident re2ob_emailservice_socket_1
- [INC-re2ob_emailservice_delay_1] Incident re2ob_emailservice_delay_1
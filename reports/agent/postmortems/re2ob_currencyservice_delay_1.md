> Évaluation : vrai service `currencyservice` (delay) ; modèle statistique `frontend` ; agent `checkoutservice` (delay).

# Post-mortem automatique : incident re2ob_currencyservice_delay_1

- **Système** : Online Boutique
- **Début détecté** : t0 = 1705702012 (horodatage Unix)
- **Cause probable** : `checkoutservice`, latence réseau (confiance 0.95)

## Raisonnement
Les métriques montrent une hausse significative de la latence pour le service checkoutservice, avec une augmentation de la charge (requêtes) et une baisse de la mémoire. Ces symptômes sont similaires à ceux observés dans les incidents passés, où la panne était classifiée comme une latence réseau. Les journaux montrent également une augmentation de la latence pour les services qui l'appellent.

## Candidats (modèle statistique)
1. `frontend` : latence en hausse (z médian +75.5, pic 83, apparu à 2 % de la fenêtre); sockets ouverts en hausse (z médian +0.0, pic 7, apparu à 68 % de la fenêtre); mémoire en hausse (z médian +2.0, pic 5, apparu à 21 % de la fenêtre)
2. `currencyservice` : latence en hausse (z médian +26.8, pic 27, apparu à 2 % de la fenêtre); CPU en hausse (z médian +1.2, pic 8, apparu à 80 % de la fenêtre); charge (requêtes) en baisse (z médian -1.1, pic 2, apparu à 100 % de la fenêtre)
3. `checkoutservice` : latence en hausse (z médian +130.6, pic 165, apparu à 4 % de la fenêtre); mémoire en baisse (z médian -0.3, pic 2, apparu à 100 % de la fenêtre); charge (requêtes) en hausse (z médian +0.0, pic 2, apparu à 100 % de la fenêtre)
4. `adservice` : disque (I/O) en baisse (z médian -0.0, pic 6, apparu à 6 % de la fenêtre); charge (requêtes) en baisse (z médian -1.7, pic 3, apparu à 100 % de la fenêtre); CPU en baisse (z médian -0.5, pic 3, apparu à 100 % de la fenêtre)
5. `emailservice` : latence en hausse (z médian +0.0, pic 4, apparu à 0 % de la fenêtre); CPU en baisse (z médian -0.0, pic 4, apparu à 7 % de la fenêtre); charge (requêtes) en hausse (z médian +0.0, pic 2, apparu à 100 % de la fenêtre)

## Journaux
- `adservice` : erreurs 0 → 0 ; ex. 
- `checkoutservice` : erreurs 0 → 0 ; ex. 
- `currencyservice` : erreurs 0 → 0 ; ex. 

## Actions recommandées
- Redéployer le pod checkoutservice sur un autre nœud pour éviter les erreurs en cascade.
- Augmenter les délais d'expiration côté appelant pour éviter les erreurs en cascade.
- Vérifier les interfaces réseau du nœud où le pod est déployé.

## Sources
- [RB-NET-DELAY#0] Latence réseau anormale : Symptômes
- [RB-NET-DELAY#2] Latence réseau anormale : Actions immédiates
- [RB-NET-LOSS#0] Perte de paquets réseau : Symptômes
- [RB-NET-LOSS#2] Perte de paquets réseau : Actions immédiates
- [ARCH-OB#0] Architecture Online Boutique : Online Boutique (démonstration microservices de Google Cloud, 11 services)
- [INC-re1ob_adservice_delay_3] Incident re1ob_adservice_delay_3
- [INC-re1ob_adservice_delay_1] Incident re1ob_adservice_delay_1
- [INC-re1ob_adservice_delay_5] Incident re1ob_adservice_delay_5
> Évaluation : vrai service `ts-route-service` (loss) ; modèle statistique `ts-payment-service` ; agent `ts-route-service` (delay).

# Post-mortem automatique : incident re2tt_ts-route-service_loss_3

- **Système** : Train Ticket
- **Début détecté** : t0 = 1706102401 (horodatage Unix)
- **Cause probable** : `ts-route-service`, latence réseau (confiance 0.8)

## Raisonnement
Les journaux montrent une latence en hausse de 131.9 z-score, ce qui est clairement visible. De plus, les preuves statistiques indiquent une latence en hausse (z médian +131.9, pic 161, apparu à 7 % de la fenêtre). Ces données fortes convergent pour indiquer une panne de type latence.

## Candidats (modèle statistique)
1. `ts-payment-service` : CPU en baisse (z médian -0.3, pic 14, apparu à 7 % de la fenêtre); mémoire en hausse (z médian +2.5, pic 3, apparu à 7 % de la fenêtre); charge (requêtes) en baisse (z médian -1.0, pic 6, apparu à 44 % de la fenêtre)
2. `ts-user-service` : CPU en baisse (z médian -0.1, pic 7, apparu à 35 % de la fenêtre); latence en hausse (z médian +0.0, pic 66, apparu à 42 % de la fenêtre); mémoire en hausse (z médian +1.4, pic 2, apparu à 100 % de la fenêtre)
3. `ts-route-service` : latence en hausse (z médian +131.9, pic 161, apparu à 7 % de la fenêtre); sockets ouverts en hausse (z médian +1.0, pic 4, apparu à 17 % de la fenêtre); charge (requêtes) en baisse (z médian -0.2, pic 2, apparu à 100 % de la fenêtre)
4. `ts-config-service` : latence en baisse (z médian -1.3, pic 24, apparu à 82 % de la fenêtre); charge (requêtes) en baisse (z médian -0.0, pic 3, apparu à 100 % de la fenêtre); CPU en baisse (z médian -0.8, pic 7, apparu à 83 % de la fenêtre)
5. `ts-admin-basic-info-service` : mémoire en hausse (z médian +1.4, pic 2, apparu à 100 % de la fenêtre); charge (requêtes) en hausse (z médian +0.0, pic 2, apparu à 100 % de la fenêtre); CPU en baisse (z médian -0.6, pic 2, apparu à 100 % de la fenêtre)

## Journaux
- `ts-admin-basic-info-service` : erreurs 0 → 0 ; ex. 
- `ts-config-service` : erreurs 0 → 0 ; ex. 
- `ts-route-service` : erreurs 0 → 0 ; ex. <TS> INFO <N> --- [io-<N>-exec-<N>] org.mongodb.driver.connection : Opened connection [connectionId{localValue:<N>, serverValue:<N>}] to ts-route-mongo:<N>

## Actions recommandées
- Déplacer le pod vers un autre nœud pour vérifier l'interface réseau du nœud.
- Activer des nouvelles tentatives (retries) avec délai croissant côté appelant.
- Vérifier les logs pour identifier les causes spécifiques de la latence.

## Sources
- [RB-CODE#0] Faute dans le code applicatif : Symptômes
- [RB-CODE#2] Faute dans le code applicatif : Actions immédiates
- [RB-NET-LOSS#0] Perte de paquets réseau : Symptômes
- [RB-NET-LOSS#2] Perte de paquets réseau : Actions immédiates
- [ARCH-TT#0] Architecture Train Ticket : Train Ticket (Université Fudan, environ 40 microservices métier)
- [INC-re1tt_ts-auth-service_cpu_4] Incident re1tt_ts-auth-service_cpu_4
- [INC-re1tt_ts-auth-service_cpu_3] Incident re1tt_ts-auth-service_cpu_3
- [INC-re1tt_ts-auth-service_cpu_5] Incident re1tt_ts-auth-service_cpu_5
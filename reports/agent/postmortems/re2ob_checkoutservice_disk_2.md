> Évaluation : vrai service `checkoutservice` (disk) ; modèle statistique `checkoutservice` ; agent `checkoutservice` (disk).

# Post-mortem automatique : incident re2ob_checkoutservice_disk_2

- **Système** : Online Boutique
- **Début détecté** : t0 = 1705765528 (horodatage Unix)
- **Cause probable** : `checkoutservice`, disque (I/O) (confiance 0.95)

## Raisonnement
Les journaux montrent une hausse continue du CPU (temps d'attente I/O) et de la latence du service checkoutservice, ce qui ressemble à une saturation CPU. Les indicateurs disque montrent une hausse continue, ce qui confirme la panne disque. Les actions immédiates recommandées dans la documentation sont de suspendre la tâche concurrente ou de déplacer le pod vers un nœud moins chargé.

## Candidats (modèle statistique)
1. `checkoutservice` : disque (I/O) en hausse (z médian +10673526758289610.0, pic 11626563268362698, apparu à 3 % de la fenêtre); mémoire en hausse (z médian +692.3, pic 692, apparu à 2 % de la fenêtre); CPU en hausse (z médian +194.9, pic 201, apparu à 2 % de la fenêtre)
2. `emailservice` : latence en hausse (z médian +109224142541701.0, pic 2190550858753013, apparu à 0 % de la fenêtre); mémoire en hausse (z médian +2.4, pic 3, apparu à 68 % de la fenêtre); CPU en baisse (z médian -0.5, pic 6, apparu à 21 % de la fenêtre)
3. `paymentservice` : mémoire en hausse (z médian +2.6, pic 4, apparu à 57 % de la fenêtre); charge (requêtes) en baisse (z médian -0.1, pic 2, apparu à 100 % de la fenêtre); CPU en hausse (z médian +0.1, pic 2, apparu à 100 % de la fenêtre)
4. `adservice` : disque (I/O) en hausse (z médian +5.0, pic 9, apparu à 5 % de la fenêtre); mémoire en hausse (z médian +1.3, pic 2, apparu à 100 % de la fenêtre); CPU en baisse (z médian -0.8, pic 1, apparu à 100 % de la fenêtre)
5. `frontend` : CPU en baisse (z médian -0.6, pic 15, apparu à 8 % de la fenêtre); sockets ouverts en hausse (z médian +3.2, pic 3, apparu à 45 % de la fenêtre); charge (requêtes) en baisse (z médian -0.1, pic 2, apparu à 100 % de la fenêtre)

## Journaux
- `adservice` : erreurs 0 → 0 ; ex. 
- `checkoutservice` : erreurs 0 → 0 ; ex. 
- `emailservice` : erreurs 0 → 0 ; ex. 

## Actions recommandées
- Suspendre la tâche concurrente du service checkoutservice
- Déplacer le pod checkoutservice vers un nœud moins chargé
- Augmenter la limite mémoire du pod checkoutservice si la marge est trop faible

## Sources
- [RB-DISK#0] Saturation des entrées-sorties disque : Symptômes
- [RB-DISK#2] Saturation des entrées-sorties disque : Actions immédiates
- [RB-MEM#0] Fuite ou saturation mémoire : Symptômes
- [RB-MEM#2] Fuite ou saturation mémoire : Actions immédiates
- [ARCH-OB#0] Architecture Online Boutique : Online Boutique (démonstration microservices de Google Cloud, 11 services)
- [INC-re2ob_checkoutservice_mem_3] Incident re2ob_checkoutservice_mem_3
- [INC-re1ob_checkoutservice_cpu_3] Incident re1ob_checkoutservice_cpu_3
- [INC-re1ob_checkoutservice_cpu_2] Incident re1ob_checkoutservice_cpu_2
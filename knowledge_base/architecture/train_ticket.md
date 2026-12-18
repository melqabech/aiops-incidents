---
id: ARCH-TT
titre: Architecture Train Ticket
systeme: tt
---
# Train Ticket (Université Fudan, environ 40 microservices métier)

Système de réservation de billets de train, le plus grand des trois (plus de 60 conteneurs).
- **ts-ui-dashboard** : point d'entrée (passerelle web).
- **ts-auth-service** : authentification et jetons ; appelé par presque tous les parcours.
- **ts-user-service**, **ts-verification-code-service** : comptes et captcha.
- **ts-route-service**, **ts-travel-service**, **ts-train-service**, **ts-station-service**, **ts-basic-service** : itinéraires, trajets, trains, gares, informations de base.
- **ts-order-service**, **ts-order-other-service**, **ts-preserve-service** : commandes et réservation.
- **ts-price-service**, **ts-payment-service**, **ts-inside-payment-service** : prix et paiement.
- Chaque service métier a souvent sa base MongoDB (`ts-*-mongo`).

Avec autant de services, une panne se propage largement : beaucoup d'indicateurs bougent, ce qui rend la localisation plus difficile que sur les deux autres systèmes.

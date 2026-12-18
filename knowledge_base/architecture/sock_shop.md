---
id: ARCH-SS
titre: Architecture Sock Shop
systeme: ss
---
# Sock Shop (démonstration microservices de Weaveworks)

- **front-end** (Node.js) : point d'entrée web.
- **catalogue** (Go) + base **catalogue-db** (MySQL) : catalogue de chaussettes.
- **carts** (Java Spring) + **carts-db** (MongoDB) : paniers.
- **orders** (Java Spring) + **orders-db** (MongoDB) : commandes ; appelle carts, user, payment, shipping.
- **payment** (Go) : autorisation de paiement.
- **user** (Go) + **user-db** (MongoDB) : comptes clients.
- **shipping** (Java) et **queue-master** (Java) avec **rabbitmq** : expédition asynchrone.

Les métriques d'une base (`carts-db_cpu`, etc.) sont rattachées à leur service (`carts`).

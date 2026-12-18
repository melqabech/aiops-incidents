---
id: ARCH-OB
titre: Architecture Online Boutique
systeme: ob
---
# Online Boutique (démonstration microservices de Google Cloud, 11 services)

- **frontend** (Go) : serveur HTTP du site ; point d'entrée de tout le trafic utilisateur. Une hausse de sa latence est le symptôme le plus visible, rarement la cause.
- **checkoutservice** (Go) : orchestre la commande ; appelle cart, productcatalog, currency, shipping, payment, email.
- **cartservice** (C#) : panier, stocké dans **redis**.
- **productcatalogservice** (Go) : catalogue produits.
- **currencyservice** (Node.js) : conversion de devises ; service le plus sollicité (QPS le plus élevé).
- **paymentservice** (Node.js) : paiement (simulé).
- **shippingservice** (Go) : frais et expédition (simulés).
- **emailservice** (Python) : e-mail de confirmation.
- **recommendationservice** (Python) : recommandations ; appelle productcatalog.
- **adservice** (Java) : publicités contextuelles.

Propagation typique : une panne d'un service appelé par checkoutservice ou frontend remonte vers ces deux services sous forme de latence ou d'erreurs.

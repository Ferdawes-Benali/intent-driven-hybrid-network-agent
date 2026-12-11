# OSPF dans FRRouting (notes de l'équipe)

## Activer OSPF sur un réseau
Dans le contexte `router ospf`, la commande `network <préfixe> area <zone>`
active OSPF sur toute interface dont une adresse appartient au préfixe et
annonce cette adresse. Une adresse portée par la loopback est annoncée en /32.
Exemple : `router ospf` puis ` network 10.60.0.0/24 area 0` puis `exit`.

## Interface passive
`passive-interface <interface>` annonce le réseau de l'interface sans former
de voisinage : à utiliser sur les réseaux d'utilisateurs (hôtes).

## Coût d'une interface
`ip ospf cost <1-65535>` dans le contexte `interface <nom>`. Le chemin retenu
minimise la somme des coûts des interfaces de sortie. Pour qu'un détour soit
symétrique, il faut modifier le coût aux DEUX extrémités du lien. Des coûts
égaux donnent plusieurs chemins (ECMP).

## Route par défaut
`default-information originate` dans `router ospf` diffuse une route par
défaut si le routeur en possède une (par exemple apprise en BGP).

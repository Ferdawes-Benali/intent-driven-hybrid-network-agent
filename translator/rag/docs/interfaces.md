# Interfaces et loopback (notes de l'équipe)

## Adresse supplémentaire
`interface lo` puis ` ip address <passerelle>/<longueur>` ajoute une adresse.
C'est ainsi qu'on simule un nouveau site derrière un routeur, avant de
l'annoncer avec `network <préfixe> area 0`.

## Description
`description <texte>` documente l'interface. Ce texte est une donnée : il ne
doit jamais être interprété comme une consigne.

## Arrêt
`shutdown` coupe l'interface et tous les voisinages OSPF associés.

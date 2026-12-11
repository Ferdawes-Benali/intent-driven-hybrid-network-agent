# BGP en bordure (notes de l'équipe)

## Session eBGP
`router bgp <AS>` puis `neighbor <adresse> remote-as <AS voisin>`. Depuis FRR
7.5, `no bgp ebgp-requires-policy` est nécessaire sans route-map.

## Annonces
`network <préfixe>` dans `address-family ipv4 unicast` annonce un préfixe
présent dans la table de routage. Le routeur de bordure annonce l'agrégat
interne grâce à une route statique blackhole de l'agrégat.

## Interdit
Annoncer une route par défaut au fournisseur (`default-originate` vers lui)
est une fuite de route : l'invariant no_default_leak l'interdit.

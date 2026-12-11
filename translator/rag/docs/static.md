# Routes statiques (notes de l'équipe)

## Route blackhole
`ip route <préfixe> blackhole` jette les paquets vers ce préfixe sur le
routeur. Sa distance administrative (1) l'emporte sur OSPF (110). FRRouting ne
filtre pas les paquets : pour isoler un réseau A d'un réseau B, on pose la
route blackhole vers B sur le routeur d'accès de A, à condition que ce routeur
ne fasse transiter aucun autre trafic vers B.

## Retirer une route
`no ip route <préfixe> blackhole` supprime la route. Retirer une isolation
existante peut violer un invariant de sécurité.

## Route par défaut statique
`ip route 0.0.0.0/0 blackhole` sur un routeur d'accès coupe la sortie
Internet de ses hôtes sans toucher aux routes internes plus précises.

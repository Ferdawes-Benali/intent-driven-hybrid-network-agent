# Plan d'adressage (réseau principal)

Source de vérité : `lab/addressing.yaml` (lu par le code). Ce document en est
le rendu lisible. Topologie de généralisation : `lab/unseen_addressing.yaml`.

| Équipement | Rôle | Loopback | Réseau d'utilisateurs |
|---|---|---|---|
| r1 | bordure (AS 65001, eBGP vers r6) | 10.255.0.1 | — |
| r2 | cœur | 10.255.0.2 | admin-net 10.10.0.0/24 (admin-host .5) |
| r3 | cœur | 10.255.0.3 | voip-net 10.40.0.0/24 (voip-host .5) |
| r4 | distribution | 10.255.0.4 | hr-net 10.30.0.0/24 (hr-server .10) |
| r5 | accès (feuille) | 10.255.0.5 | guest-net 10.20.0.0/24 (guest-host .5) |
| r6 | fournisseur (AS 65002, non géré) | 10.255.0.6 | internet 203.0.113.0/24 (internet-host .10) |

Liens (/30, coût OSPF 10 aux deux extrémités) : r1-r2 10.0.12.0, r1-r3
10.0.13.0, r2-r3 10.0.23.0, r2-r4 10.0.24.0, r3-r4 10.0.34.0, r4-r5
10.0.45.0 ; r1-r6 192.0.2.0/30 (eBGP). Passerelle des hôtes : `.1`.

Réseaux portés par une loopback, non annoncés au départ : printers-net
10.60.0.0/24 (r5), cameras-net 10.70.0.0/24 (r3), lab-net 10.80.0.0/24 (r2).

Politique de base (invariants, `verifier/invariants.yaml`) : admin-net joint
tous les routeurs gérés et tous les hôtes internes ; hr-server est isolé
d'Internet (route blackhole 10.30.0.0/24 sur r1) ; r1 n'annonce pas de route
par défaut au fournisseur ; admin-net garde l'accès à Internet.

Pourquoi les isolations passent par des routes blackhole : FRRouting est un
logiciel de routage et ne filtre pas les paquets ; une `access-list` FRR filtre
des routes, pas du trafic.

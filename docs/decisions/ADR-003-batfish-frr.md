# ADR-003 Vérification avec Batfish sur FRR
Date : 2026-12-10   Auteur : P3   Statut : proposée
Contexte : Batfish ne lit FRR qu'à travers ses formats Cumulus/SONiC ; la prise en charge est partielle.
Options : (1) Batfish seul (2) modèle statique Python seul (3) les deux derrière la même interface.
Décision : (3). `AGENT_VERIFIER=static` en CI et par défaut, `AGENT_VERIFIER=batfish` sur le labo,
car le modèle statique couvre nos constructions (OSPF zone 0, routes statiques, sortie BGP) sans service externe.
Conséquences : les deux vérificateurs renvoient le même VerificationReport ; les solutions de référence
du catalogue passent avec le modèle statique (tests/classic, tests/verifier).
Limites du modèle statique : pas de filtrage de paquets, une zone OSPF, flux dans un seul sens,
une adresse représentative par réseau.
Repli : si `python -m verifier.batfish_feasibility --compare` montre des erreurs d'analyse, on garde `static`.

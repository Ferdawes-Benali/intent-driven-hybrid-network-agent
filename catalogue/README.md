# catalogue/ — intentions de référence (P4, tous écrivent)

Un fichier `intents/INNN.yaml` par intention (30 : 8 par membre, 6 pour P4),
séparation réglage/test gelée dans `splits.yaml` (10/20).

```yaml
id: I001                 # I + 3 chiffres
author: P1               # P1 | P2 | P3 | P4
split: tune              # tune | test (identique à splits.yaml)
category: isolation      # reachability | isolation | waypoint | preferred_path | add_site
expected: implement      # implement | clarify | refuse  (20 % clarify/refuse)
text: Isoler le VLAN invités du serveur RH
lang: fr
paraphrases:             # au moins 2, dont une en anglais
- {lang: fr, text: ...}
- {lang: en, text: ...}
params: {src: guest-net, dst: hr-net}       # saisis par l'opérateur (bras classique)
gold_spec:                                  # obligatoire si implement
  properties:
  - {kind: isolated, src: guest-net, dst: hr-server}
gold_configs: gold/I001/                    # configurations COMPLÈTES des routeurs modifiés
gold_answer: {status: clarify, question: ...}   # si clarify ou refuse
checkers:                                   # exécutés sur le réseau, depuis un hôte
- {fn: isolated, src: guest-host, dst: hr-server}     # au moins un négatif
- {fn: reachable, src: guest-host, dst: internet-host} # et un positif
```

Noms utilisables : `docs/addressing.md`. Vérifier : `make catalogue`.
`oracle.py` simule la validation humaine ; `checkers.py` n'utilise que netctl.

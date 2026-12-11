# catalogue/ — intentions de référence

Un fichier `intents/INNN.yaml` par intention (30 au total, 8 par membre pour P1–P3,
6 pour P4). Séparation réglage/test gelée dans `splits.yaml` (10 tune / 20 test) :
aucun module ne règle ses paramètres sur l'ensemble de test.
Chaque membre ajoute ses propres intentions dans sa PR.

```yaml
id: I025                 # I + 3 chiffres, identique au nom du fichier
author: P4               # P1 | P2 | P3 | P4
split: test              # tune | test (identique à splits.yaml)
category: reachability   # reachability | isolation | waypoint | preferred_path | add_site
expected: implement      # implement | clarify | refuse
text: ...
lang: fr
paraphrases:             # au moins 2, dont une en anglais
- {lang: fr, text: ...}
- {lang: en, text: ...}
params: {...}            # saisis par l'opérateur (bras classique, classic/render.py)
gold_spec:               # obligatoire si implement
  properties:
  - {kind: reachable, src: voip-net, dst: lab-net}
gold_configs: gold/I025/ # configurations COMPLÈTES des routeurs modifiés
gold_answer: {status: refuse, reason: ...}   # si clarify ou refuse
checkers:                # sondes après déploiement : reachable | isolated | path_via
- {fn: reachable, src: voip-host, dst: lab-net}
```

Noms utilisables : ceux de `verifier/inventory.yaml`.

Vérifier : `make catalogue` (ou `python -m catalogue.validate`). Le script contrôle le
schéma, `splits.yaml`, que chaque référence passe le vérificateur statique et que la
spécification n'est pas déjà vraie sur le réseau de base.

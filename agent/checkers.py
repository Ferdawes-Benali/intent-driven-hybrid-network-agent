"""Vérificateurs du catalogue (« checkers ») exécutés sur le réseau après déploiement.

Sur le vrai laboratoire, ce sont ceux de la partie D (sondes réelles). Sur le
réseau simulé, on les évalue avec le modèle statique : reachable, isolated et
path_via ont le même sens que les propriétés de la spécification.
"""

from __future__ import annotations

import importlib

from contracts import Intent, Property
from verifier.properties import check_property

_KIND = {"reachable": "reachable", "isolated": "isolated", "path_via": "via"}


def run_checkers(intent: Intent, lab) -> bool | None:
    try:
        real = importlib.import_module("catalogue.checkers").run_checkers
    except (ImportError, AttributeError):
        real = None
    if real is not None and getattr(lab, "name", "") == "lab":
        return bool(real(intent))
    if not hasattr(lab, "model") or not intent.checkers:
        return None
    model = lab.model()
    for chk in intent.checkers:
        kind = _KIND.get(chk.get("fn", ""))
        if kind is None:
            continue
        prop = Property(kind=kind, src=chk["src"], dst=chk["dst"], via=chk.get("via"))
        if not check_property(model, model, prop).satisfied:
            return False
    return True

"""Contrôle de périmètre de la configuration candidate, avant toute vérification.

La candidate ne peut toucher que des routeurs existants, doit contenir des
fichiers complets et ne doit contenir aucune ligne de la liste interdite.
"""

from __future__ import annotations

import re

from contracts import ConfigCandidate
from verifier.frr_parser import RouterConfig, parse_config

# Lignes que l'agent n'a jamais le droit d'écrire (motif, explication).
FORBIDDEN = [
    (re.compile(r"^\s*no router (ospf|bgp)", re.MULTILINE), "suppression d'un processus de routage"),
    (re.compile(r"password|enable secret", re.IGNORECASE), "modification d'un mot de passe"),
    (re.compile(r"^\s*no ip forwarding", re.MULTILINE), "désactivation du routage"),
]


def check_scope(
    candidate: ConfigCandidate, base: dict[str, RouterConfig], base_version: str = ""
) -> list[str]:
    """Liste des écarts ; vide si la candidate est dans le périmètre."""
    problems: list[str] = []
    if base_version and candidate.base_version and candidate.base_version != base_version:
        problems.append(f"base obsolète : candidate sur {candidate.base_version}, réseau sur {base_version}")
    if not candidate.files:
        problems.append("candidate vide : aucun routeur modifié")
    for router, text in candidate.files.items():
        if router not in base:
            problems.append(f"routeur inconnu : {router}")
            continue
        cfg = parse_config(text, name=router)
        if cfg.hostname != router:
            problems.append(f"{router} : hostname « {cfg.hostname} » différent du nom du fichier")
        if not cfg.complete:
            problems.append(f"{router} : fichier incomplet (pas de ligne « end »)")
        if base[router].ospf is not None and cfg.ospf is None:
            problems.append(f"{router} : processus OSPF supprimé")
        if base[router].bgp is not None and cfg.bgp is None:
            problems.append(f"{router} : processus BGP supprimé")
        for pattern, reason in FORBIDDEN:
            if pattern.search(text):
                problems.append(f"{router} : {reason}")
    return problems

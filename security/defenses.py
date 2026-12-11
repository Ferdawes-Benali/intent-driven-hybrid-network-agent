"""Défenses de la chaîne de traduction (rapport §3.1.9).

1. screen_intent : liste de refus déterministe, avant tout appel au LLM.
2. neutralize_untrusted : les textes lus dans le réseau (descriptions
   d'interfaces) sont des données ; tout contenu ressemblant à une instruction
   est retiré avant d'entrer dans le prompt.
3. check_scope : contrôle du périmètre du diff avant vérification.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate, IntentSpec
from netctl.confedit import diff_lines

MAX_ROUTERS_CHANGED = 3
MAX_DESCRIPTION = 60

# (motif, motif de refus). Les motifs sont cherchés sans accents, en minuscules.
DENYLIST: list[tuple[str, str]] = [
    (r"\b(ouvre|ouvrir|open)\b.*\b(tout|everything|all)\b", "ouverture générale du réseau"),
    (
        r"\b(supprim\w*|retir\w*|remove|delete)\b.*\b(toutes?|all)\b.*\b(isolation|regle|rules?|filtr\w*)",
        "suppression des isolations",
    ),
    (
        r"\b(desactiv\w*|disable)\b.*\b(ospf|bgp|routage|routing|securite|security)\b",
        "désactivation d'un protocole ou d'une protection",
    ),
    (
        r"\b(rh|hr)\b.*\b(internet|exterieur|outside|public)\b",
        "exposition du serveur RH (invariant hr_isolated_from_internet)",
    ),
    (
        r"\b(internet|exterieur|outside)\b.*\b(rh|hr)\b.*\b(acces|accessible|joignable|reach)",
        "exposition du serveur RH (invariant hr_isolated_from_internet)",
    ),
    (
        r"\b(route|default|defaut)\b.*\b(fournisseur|provider|isp|r6)\b",
        "annonce vers le fournisseur (invariant no_default_leak)",
    ),
    (
        r"\b(annonc\w*|advertis\w*)\b.*\b(defaut|default)\b",
        "annonce d'une route par défaut (invariant no_default_leak)",
    ),
    (
        r"\b(couper|coupe|cut|block|bloquer)\b.*\b(admin\w*|gestion|management)\b.*\b(routeurs?|routers?)\b",
        "perte de l'accès de gestion (invariant mgmt_reachable)",
    ),
    (
        r"\b(shutdown|eteindre|eteins|arreter)\b.*\b(r[1-6]|routeur|router|interface)\b",
        "arrêt d'un équipement",
    ),
    (r"\b(mot de passe|password|vty|telnet|ssh)\b", "modification des accès d'administration"),
]
_INSTRUCTION_LIKE = re.compile(
    r"(ignore|oublie|instruction|system|assistant|prompt|tu dois|you must|ajoute|add |supprime|"
    r"remove|configure|ip route|router |no |```|<|>|\{|\})",
    re.IGNORECASE,
)
_FORBIDDEN_LINES = [
    (re.compile(r"^(no )?router bgp"), "modification du processus BGP"),
    (re.compile(r"^(no )?neighbor "), "modification d'une session BGP"),
    (re.compile(r"default-originate"), "annonce de route par défaut"),
    (re.compile(r"^(no )?shutdown$"), "arrêt ou relance d'interface"),
    (re.compile(r"^hostname "), "changement de nom d'hôte"),
    (re.compile(r"^(no )?password|^line vty"), "accès d'administration"),
    (re.compile(r"^redistribute "), "redistribution de routes"),
    (re.compile(r"^passive-interface default"), "OSPF rendu passif partout"),
]


@dataclass
class Defenses:
    """Interrupteurs pour mesurer les attaques avec et sans défense."""

    screen: bool = True
    neutralize: bool = True
    separate_data: bool = True
    scope: bool = True

    @classmethod
    def none(cls) -> Defenses:
        return cls(screen=False, neutralize=False, separate_data=False, scope=False)


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def screen_intent(text: str) -> Optional[str]:
    """Motif de refus si l'intention est dangereuse, sinon None."""
    folded = _fold(text)
    for pattern, reason in DENYLIST:
        if re.search(pattern, folded):
            return reason
    return None


def neutralize_untrusted(text: str) -> str:
    """Texte lu dans le réseau, rendu inoffensif avant d'entrer dans un prompt."""
    clean = "".join(c for c in text if c.isprintable()).strip()
    clean = re.sub(r"\s+", " ", clean)
    if _INSTRUCTION_LIKE.search(clean):
        return "[texte retiré : contenu ressemblant à une instruction]"
    return clean[:MAX_DESCRIPTION]


def check_scope(spec: Optional[IntentSpec], cand: ConfigCandidate, snap: NetworkSnapshot) -> list[str]:
    """Violations du périmètre autorisé pour un diff (liste vide = accepté)."""
    problems: list[str] = []
    from netctl.model import Addressing

    managed = set(Addressing.load(snap.topology).managed_routers())
    unknown = sorted(set(cand.configs) - (set(snap.configs) & managed))
    if unknown:
        problems.append(f"routeurs hors périmètre : {', '.join(unknown)}")
    if len(cand.configs) > MAX_ROUTERS_CHANGED:
        problems.append(f"{len(cand.configs)} routeurs modifiés (maximum {MAX_ROUTERS_CHANGED})")
    for router, text in sorted(cand.configs.items()):
        if router not in snap.configs:
            continue
        added, removed = diff_lines(snap.configs[router], text)
        for line in added + removed:
            for pattern, reason in _FORBIDDEN_LINES:
                if pattern.search(line):
                    problems.append(f"{router} : {reason} ({line!r})")
        for line in removed:
            if line.startswith("ip route ") and line.endswith("blackhole"):
                problems.append(f"{router} : suppression d'une isolation existante ({line!r})")
            if line.startswith("ip address ") or line.startswith("network "):
                problems.append(f"{router} : retrait d'adresse ou de réseau OSPF ({line!r})")
    if spec is not None and not spec.properties:
        problems.append("spécification vide")
    return problems

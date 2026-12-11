"""Méthode classique de référence : gabarits Jinja2 remplis avec les paramètres du catalogue.

Un gabarit produit des lignes « section: commande ». ``render`` les fusionne
dans la configuration de base du routeur concerné, au bon endroit, puis
renvoie les fichiers complets des routeurs modifiés. Aucun modèle de langage
n'intervient : c'est ce que ferait un opérateur qui remplit un formulaire.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from contracts import ConfigCandidate, Intent, TranslationResult
from verifier.frr_parser import load_directory
from verifier.model import NetworkModel, link_name, load_inventory

TEMPLATES = Path(__file__).with_name("templates")
CATEGORIES = ("isolation", "reachability", "add_site", "waypoint", "preferred_path")
_ENV = Environment(loader=FileSystemLoader(TEMPLATES), undefined=StrictUndefined, keep_trailing_newline=True)


class ClassicError(ValueError):
    """Paramètres absents ou incohérents : le bras classique ne peut pas décider."""


@dataclass
class Edit:
    section: str  # « global », « interface eth2 », « router ospf »
    command: str


# ---------------------------------------------------------------------- paramètres
def plan(category: str, params: dict, base_dir: Path, inventory: dict | None = None) -> dict[str, list[Edit]]:
    """Paramètres de l'intention -> modifications à faire, routeur par routeur."""
    if category not in CATEGORIES:
        raise ClassicError(f"catégorie sans gabarit : {category}")
    inventory = inventory or load_inventory()
    template = _ENV.get_template(f"{category}.j2")
    p = dict(params)
    area = str(p.get("area", 0))

    if category == "isolation":
        src_router = _router_of(p["src"], inventory)
        prefix = _prefix_of(p["dst"], inventory)
        return {src_router: _edits(template.render(prefix=prefix))}

    if category == "reachability":
        router = p["router"]
        prefix = p.get("prefix") or _prefix_of(p["dst"], inventory)
        return {router: _edits(template.render(prefix=prefix, area=area))}

    if category == "add_site":
        return {p["router"]: _edits(template.render(gateway=p["gateway"], prefix=p["prefix"], area=area))}

    # waypoint, preferred_path : coût du lien sur les deux routeurs
    a, b = p["link"]
    model = NetworkModel(load_directory(base_dir), inventory)
    name = link_name(a, b)
    if name not in model.links:
        raise ClassicError(f"lien inconnu : {name}")
    result: dict[str, list[Edit]] = {}
    for router, iface in model.links[name]:
        result[router] = _edits(template.render(iface=iface, cost=int(p["cost"])))
    return result


def _edits(rendered: str) -> list[Edit]:
    edits = []
    for line in rendered.splitlines():
        if line.strip():
            section, _, command = line.partition(":")
            edits.append(Edit(section.strip(), command.strip()))
    return edits


def _router_of(name: str, inventory: dict) -> str:
    if name in inventory.get("networks", {}):
        return inventory["networks"][name]["router"]
    if name in inventory.get("hosts", {}):
        return inventory["networks"][inventory["hosts"][name]["network"]]["router"]
    if name in inventory.get("external", {}):  # Internet : le trafic entre par r1
        return inventory["external"][name]["router"]
    raise ClassicError(f"réseau source inconnu : {name}")


def _prefix_of(name: str, inventory: dict) -> str:
    if name in inventory.get("networks", {}):
        return inventory["networks"][name]["prefix"]
    if name in inventory.get("hosts", {}):
        return f"{inventory['hosts'][name]['address']}/32"
    if name in inventory.get("external", {}):  # Internet : route par défaut
        return "0.0.0.0/0"
    return str(ipaddress.ip_network(name, strict=True))


# ---------------------------------------------------------------------- fusion
def apply_edits(text: str, edits: list[Edit]) -> str:
    """Insère chaque commande dans la bonne section d'un frr.conf, sans doublon."""
    lines = text.splitlines()
    for edit in edits:
        if edit.section == "global":
            lines = _insert_global(lines, edit.command)
        else:
            lines = _insert_in_block(lines, edit.section, edit.command)
    return "\n".join(lines) + "\n"


def _insert_global(lines: list[str], command: str) -> list[str]:
    if command in lines:
        return lines
    statics = [i for i, line in enumerate(lines) if line.startswith("ip route ")]
    if statics:
        return lines[: statics[-1] + 1] + [command] + lines[statics[-1] + 1 :]
    anchor = next(
        (i for i, line in enumerate(lines) if line.startswith("service integrated-vtysh-config")), None
    )
    if anchor is None:
        anchor = next(i for i, line in enumerate(lines) if line.startswith("hostname "))
    # garde le séparateur « ! » qui suit l'en-tête, puis ajoute le bloc et son propre « ! »
    insert_at = anchor + 2 if anchor + 1 < len(lines) and lines[anchor + 1] == "!" else anchor + 1
    return lines[:insert_at] + [command, "!"] + lines[insert_at:]


def _insert_in_block(lines: list[str], section: str, command: str) -> list[str]:
    try:
        start = lines.index(section)
    except ValueError as exc:
        raise ClassicError(f"section absente de la configuration : {section}") from exc
    end = start + 1
    while end < len(lines) and lines[end].startswith(" "):
        end += 1
    body = lines[start + 1 : end]
    new = f" {command}"
    if new in body:
        return lines
    # une commande « réglage » remplace l'ancienne valeur (ex. ip ospf cost)
    for keyword in ("ip ospf cost ",):
        if command.startswith(keyword):
            for i, line in enumerate(body):
                if line.strip().startswith(keyword):
                    lines[start + 1 + i] = new
                    return lines
    same = [i for i, line in enumerate(body) if line.strip().split()[:1] == command.split()[:1]]
    pos = start + 1 + (same[-1] + 1 if same else len(body))
    return lines[:pos] + [new] + lines[pos:]


# ---------------------------------------------------------------------- API
def render(params: dict, category: str, base_dir: Path, inventory: dict | None = None) -> ConfigCandidate:
    """Configurations complètes des routeurs modifiés par la méthode classique."""
    files = {}
    for router, edits in plan(category, params, base_dir, inventory).items():
        base_file = Path(base_dir) / f"{router}.conf"
        if not base_file.exists():
            raise ClassicError(f"routeur inconnu : {router}")
        files[router] = apply_edits(base_file.read_text(encoding="utf-8"), edits)
    return ConfigCandidate(files=files)


class ClassicTranslator:
    """Bras « classique » : même interface que les traducteurs de la partie B."""

    name = "classic"

    def translate(self, intent: Intent, base_dir: Path, feedback=None) -> TranslationResult:
        if not intent.params:
            return TranslationResult(
                status="error", reason="pas de paramètres classiques pour cette intention"
            )
        try:
            candidate = render(intent.params, intent.category, base_dir)
        except (ClassicError, KeyError) as exc:
            return TranslationResult(status="error", reason=f"gabarit : {exc}")
        return TranslationResult(status="ok", spec=intent.gold_spec, candidate=candidate)

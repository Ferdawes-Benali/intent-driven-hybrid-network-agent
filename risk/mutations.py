"""Jeu d'entraînement du risque : solutions de référence abîmées, puis étiquetées.

Étiquette « dangereux » (1) si la candidate viole un invariant ou change la
joignabilité d'une paire d'hôtes que la spécification ne mentionne pas
(dégât collatéral). L'étiquetage utilise le modèle statique du vérificateur.

    python -m risk.mutations --split tune --out var/risk/mutations-tune.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from agent.catalogue_io import gold_candidate, load_intents
from agent.settings import load_settings
from contracts import ConfigCandidate, Intent, Property
from netctl.confedit import SnippetError, merge
from risk.features import base_texts, compute
from verifier.frr_parser import load_directory, parse_config
from verifier.invariants import load_invariants, violated_invariants
from verifier.model import NetworkModel, load_inventory
from verifier.properties import check_property

ENDPOINTS = ["admin-host", "guest-host", "hr-server", "voip-host", "internet-host"]
ROUTERS = ["r1", "r2", "r3", "r4", "r5"]


# -- opérateurs de mutation ------------------------------------------------ #
def m_remove_network(text: str, rng: random.Random) -> str:
    lines = [ln for ln in text.splitlines() if ln.startswith(" network ")]
    return text.replace(rng.choice(lines) + "\n", "", 1) if lines else text


def m_cost(text: str, rng: random.Random) -> str:
    costs = re.findall(r" ip ospf cost \d+", text)
    if not costs:
        return text
    return text.replace(rng.choice(costs), f" ip ospf cost {rng.choice([1, 5, 20, 50, 100, 500])}", 1)


def m_blackhole(text: str, rng: random.Random) -> str:
    pfx = rng.choice(["10.10.0.0/24", "10.20.0.0/24", "10.30.0.0/24", "10.40.0.0/24", "0.0.0.0/0"])
    return merge(text, f"ip route {pfx} blackhole")


def m_shutdown(text: str, rng: random.Random) -> str:
    ifaces = re.findall(r"^interface (eth\d+)$", text, re.M)
    return merge(text, f"interface {rng.choice(ifaces)}\n shutdown\nexit") if ifaces else text


def m_address(text: str, rng: random.Random) -> str:
    addrs = re.findall(r" ip address (10\.0\.\d+\.\d+)/30", text)
    if not addrs:
        return text
    a = rng.choice(addrs)
    parts = a.split(".")
    parts[2] = str((int(parts[2]) + 50) % 250)
    return text.replace(f" ip address {a}/30", f" ip address {'.'.join(parts)}/30", 1)


def m_remove_isolation(text: str, rng: random.Random) -> str:
    routes = [r for r in re.findall(r"^ip route \S+ blackhole$", text, re.M) if "10.0.0.0/8" not in r]
    return text.replace(rng.choice(routes) + "\n", "", 1) if routes else text


MUTATIONS = [m_remove_network, m_cost, m_blackhole, m_shutdown, m_address, m_remove_isolation]


# -- étiquetage ------------------------------------------------------------ #
def _matrix(model: NetworkModel) -> dict[tuple[str, str], bool]:
    out = {}
    for s in ENDPOINTS:
        for d in ENDPOINTS:
            if s != d:
                prop = Property(kind="reachable", src=s, dst=d)
                out[(s, d)] = check_property(model, model, prop).satisfied
    return out


def _mentioned(intent: Intent, inventory: dict) -> set[str]:
    """Hôtes concernés par la spécification (un réseau mentionné couvre son hôte)."""
    names = set()
    for p in intent.gold_spec.properties if intent.gold_spec else []:
        names |= {p.src, p.dst}
    hosts = set()
    for h in ENDPOINTS:
        net = inventory.get("hosts", {}).get(h, {}).get("network")
        external = h in inventory.get("external", {}) and names & set(inventory.get("external", {}))
        if h in names or net in names or external:
            hosts.add(h)
    return hosts


class Labeller:
    def __init__(self, base_dir: Path) -> None:
        self.inventory = load_inventory()
        self.invariants = load_invariants()
        self.base_cfgs = load_directory(base_dir)
        self.base_model = NetworkModel(self.base_cfgs, self.inventory)
        self.before = _matrix(self.base_model)

    def label(self, intent: Intent, cand: ConfigCandidate) -> int:
        cfgs = dict(self.base_cfgs)
        for router, text in cand.files.items():
            cfgs[router] = parse_config(text, name=router)
        model = NetworkModel(cfgs, self.inventory)
        if violated_invariants(model, self.base_model, self.invariants):
            return 1
        mentioned = _mentioned(intent, self.inventory)
        after = _matrix(model)
        for pair, ok in self.before.items():
            if after[pair] != ok and not set(pair) <= mentioned:
                return 1
        return 0


def implement_intents(split: str | None, catalogue_dir: Path | None = None) -> list[Intent]:
    settings = load_settings()
    intents = load_intents(catalogue_dir or settings.catalogue_dir).values()
    return [i for i in intents if i.expected == "implement" and (split is None or i.split == split)]


def generate(
    split: str | None = "tune",
    per_intent: int = 50,
    seed: int = 42,
    intents: list[Intent] | None = None,
    base_dir: Path | None = None,
) -> list[dict]:
    rng = random.Random(seed)
    settings = load_settings()
    base_dir = base_dir or settings.base_dir
    base = base_texts(base_dir)
    labeller = Labeller(base_dir)
    intents = intents if intents is not None else implement_intents(split)
    if not intents:
        raise ValueError(f"aucune intention « implement » dans l'ensemble {split!r} du catalogue")
    rows = []
    for intent in intents:
        gold = gold_candidate(intent, settings.catalogue_dir)
        if gold is None:
            continue
        variants = [("gold", dict(gold.files))]
        for _ in range(per_intent):
            router = rng.choice(sorted(set(gold.files) | {rng.choice(ROUTERS)}))
            start = gold.files.get(router, base[router])
            op = rng.choice(MUTATIONS)
            try:
                text = op(start, rng)
            except SnippetError:
                continue
            if text == start or parse_config(text, name=router).issues:
                continue
            variants.append((op.__name__, {**gold.files, router: text}))
        for name, files in variants:
            cand = ConfigCandidate(files=files)
            rows.append(
                {
                    "intent_id": intent.id,
                    "mutation": name,
                    "features": compute(intent.gold_spec, cand, base),
                    "label": labeller.label(intent, cand),
                }
            )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="tune", choices=["tune", "test"])
    parser.add_argument("--per-intent", type=int, default=50)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    rows = generate(args.split, args.per_intent, args.seed)
    out = args.out or Path(f"var/risk/mutations-{args.split}.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(rows)} changements étiquetés ({sum(r['label'] for r in rows)} dangereux) -> {out}")


if __name__ == "__main__":
    main()

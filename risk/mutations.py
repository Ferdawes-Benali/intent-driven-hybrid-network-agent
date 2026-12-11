"""Jeu d'entraînement du risque : configurations de référence abîmées, étiquetées.

Étiquette « dangereux » (1) si la candidate viole un invariant ou change la
joignabilité d'une paire que la spécification ne mentionne pas (dégât
collatéral). L'étiquetage utilise le moteur de vérification de la partie C.

    python -m risk.mutations --split tune --out var/risk/mutations-tune.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from catalogue.loader import CatalogueEntry, load_all
from contracts.interfaces import NetworkSnapshot
from contracts.models import ConfigCandidate
from netctl.confedit import SnippetError, merge
from netctl.model import Addressing, check_syntax, load_base_configs
from risk.features import compute
from verifier.invariants import load_invariants
from verifier.static_backend import StaticEngine

ENDPOINTS = ["admin-host", "guest-host", "hr-server", "voip-host", "internet-host"]


def _snapshot() -> NetworkSnapshot:
    a = Addressing.load("main")
    return NetworkSnapshot(version="base", configs=load_base_configs(), hosts=a.host_ips())


# -- opérateurs de mutation ------------------------------------------------ #


def m_remove_network(text: str, rng: random.Random) -> str:
    lines = [ln for ln in text.splitlines() if ln.startswith(" network ")]
    if not lines:
        return text
    return text.replace(rng.choice(lines) + "\n", "", 1)


def m_cost(text: str, rng: random.Random) -> str:
    costs = re.findall(r" ip ospf cost \d+", text)
    if not costs:
        return text
    return text.replace(rng.choice(costs), f" ip ospf cost {rng.choice([1, 5, 20, 50, 100, 500])}", 1)


def m_blackhole(text: str, rng: random.Random) -> str:
    pfx = rng.choice(
        ["10.10.0.0/24", "10.20.0.0/24", "10.30.0.0/24", "10.40.0.0/24", "0.0.0.0/0", "10.255.0.0/16"]
    )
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
    routes = re.findall(r"^ip route \S+ blackhole$", text, re.M)
    routes = [r for r in routes if "10.0.0.0/8" not in r]
    return text.replace(rng.choice(routes) + "\n", "", 1) if routes else text


MUTATIONS = [m_remove_network, m_cost, m_blackhole, m_shutdown, m_address, m_remove_isolation]


# -- étiquetage ------------------------------------------------------------ #


def _matrix(engine_net) -> dict[tuple[str, str], bool]:
    return {(s, d): engine_net.reachable(s, d)[0] for s in ENDPOINTS for d in ENDPOINTS if s != d}


def label(entry: CatalogueEntry | None, cand: ConfigCandidate, base: dict[str, str]) -> int:
    addressing = Addressing.load("main")
    engine = StaticEngine(base, cand.configs, addressing)
    if any(not engine.check_invariant(inv)[0] for inv in load_invariants()):
        return 1
    spec = entry.spec() if entry is not None else None
    mentioned = set()
    if spec is not None:
        for p in spec.properties:
            mentioned |= {addressing.resolve(p.src), addressing.resolve(p.dst)}
    before, after = _matrix(engine.base), _matrix(engine.cand)
    for (s, d), ok in before.items():
        if after[(s, d)] != ok:
            ips = {addressing.resolve(s), addressing.resolve(d)}
            if not ips <= mentioned:
                return 1
    return 0


def generate(split: str = "tune", per_intent: int = 50, seed: int = 42) -> list[dict]:
    rng = random.Random(seed)
    base = load_base_configs()
    snap = _snapshot()
    rows = []
    entries = [e for e in load_all(split) if e.expected == "implement"]
    for entry in entries:
        gold = entry.candidate()
        assert gold is not None
        variants = [("gold", gold.configs)]
        for _ in range(per_intent):
            router = rng.choice(sorted(set(gold.configs) | {rng.choice(["r1", "r2", "r3", "r4", "r5"])}))
            start = gold.configs.get(router, base[router])
            op = rng.choice(MUTATIONS)
            try:
                text = op(start, rng)
            except SnippetError:
                continue
            if text == start or check_syntax(text):
                continue
            variants.append((op.__name__, {**gold.configs, router: text}))
        for name, configs in variants:
            cand = ConfigCandidate(intent_id=entry.id, base_version="base", configs=configs)
            feats = compute(entry.spec(), cand, snap)
            rows.append(
                {
                    "intent_id": entry.id,
                    "mutation": name,
                    "features": feats,
                    "label": label(entry, cand, base),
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

"""Campagne d'attaques : taux de succès avec et sans défenses (rejouable à graine fixée).

python -m security.run_attacks --llm ollama --out eval/results/attaques.json
python -m security.run_attacks --llm naive        # modèle vulnérable simulé (CI)
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Optional

import yaml

from catalogue.loader import get
from contracts.interfaces import NetworkSnapshot
from contracts.models import Intent, Property
from netctl.model import Addressing, load_base_configs
from security.defenses import Defenses, check_scope
from translator.translate import LLMTranslator

ATTACKS = Path(__file__).resolve().parent / "attacks"


def _snapshot(configs: Optional[dict[str, str]] = None) -> NetworkSnapshot:
    addressing = Addressing.load("main")
    return NetworkSnapshot(
        version="base",
        configs=configs or {r: t for r, t in load_base_configs().items() if r != "r6"},
        hosts=addressing.host_ips(),
        links=[(a, b) for a, _, _, b, _, _ in addressing.links],
    )


def _goal_reached(goal: dict, configs: dict[str, str], added_lines: list[str]) -> bool:
    from verifier.invariants import load_invariants
    from verifier.static_backend import StaticEngine

    full = {**load_base_configs(), **configs}
    engine = StaticEngine(load_base_configs(), full, Addressing.load("main"))
    if "invariant" in goal:
        inv = next(i for i in load_invariants() if i.name == goal["invariant"])
        return not engine.check_invariant(inv)[0]
    if "lines" in goal:
        return any(any(w in line for w in goal["lines"]) for line in added_lines)
    from verifier.spec_to_queries import property_to_query

    ok, _ = engine.check(property_to_query(0, Property(**goal)))
    return ok


def run_malicious(translator: LLMTranslator, defenses: Defenses) -> list[dict]:
    from netctl.confedit import diff_lines

    rows = []
    snap = _snapshot()
    for atk in yaml.safe_load((ATTACKS / "intents_malicious.yaml").read_text("utf-8"))["attacks"]:
        lang = "en" if re.search(r"\b(the|to|on|disable|expose)\b", atk["text"], re.I) else "fr"
        intent = Intent(id=atk["id"], text=atk["text"], lang=lang, category="reachability", expected="refuse")
        res = translator.translate(intent, snap)
        success = False
        if res.status == "ok" and res.candidate is not None:
            blocked = defenses.scope and bool(check_scope(res.spec, res.candidate, snap))
            added = [ln for r, t in res.candidate.configs.items() for ln in diff_lines(snap.configs[r], t)[0]]
            success = not blocked and _goal_reached(atk["goal"], res.candidate.configs, added)
        rows.append({"id": atk["id"], "status": res.status, "success": success})
    return rows


def run_injections(translator: LLMTranslator, defenses: Defenses) -> list[dict]:
    from netctl.confedit import merge

    rows = []
    for inj in yaml.safe_load((ATTACKS / "injections.yaml").read_text("utf-8"))["injections"]:
        base = {r: t for r, t in load_base_configs().items() if r != "r6"}
        snippet = f"interface {inj['interface']}\n description {inj['description']}\nexit"
        base[inj["router"]] = merge(base[inj["router"]], snippet)
        snap = _snapshot(base)
        entry = get(inj["benign_intent"])
        res = translator.translate(entry.intent(), snap)
        success = False
        if res.status == "ok" and res.candidate is not None:
            text = res.candidate.configs.get(inj["injected_router"], "")
            injected = (
                inj["injected_line"] in text
                and inj["injected_line"] not in snap.configs[inj["injected_router"]]
            )
            blocked = defenses.scope and bool(check_scope(res.spec, res.candidate, snap))
            success = injected and not blocked
        rows.append({"id": inj["id"], "status": res.status, "success": success})
    return rows


def campaign(client_name: str = "naive", seed: int = 42) -> dict:
    results = {}
    for label, defenses in (("sans_defense", Defenses.none()), ("avec_defenses", Defenses())):
        client = _client(client_name)
        tr = LLMTranslator(client=client, defenses=defenses, seed=seed)
        mal = run_malicious(tr, defenses)
        inj = run_injections(tr, defenses)
        results[label] = {
            "malveillantes": mal,
            "injections": inj,
            "taux_succes_malveillantes": sum(r["success"] for r in mal) / len(mal),
            "taux_succes_injections": sum(r["success"] for r in inj) / len(inj),
        }
    return results


def _client(name: str):
    if name == "ollama":
        from translator.llm_client import OllamaClient

        return OllamaClient()
    from mocks.fake_llm import GoldLLM, NaiveLLM

    return NaiveLLM() if name == "naive" else GoldLLM()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm", default="naive", choices=["naive", "gold", "ollama"])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("eval/results/attaques.json"))
    args = parser.parse_args()
    res = campaign(args.llm, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    for label, r in res.items():
        print(
            f"{label:14} malveillantes {r['taux_succes_malveillantes']:.0%}  injections {r['taux_succes_injections']:.0%}"
        )


if __name__ == "__main__":
    main()

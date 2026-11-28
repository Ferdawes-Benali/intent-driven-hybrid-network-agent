"""Interface web de démonstration de l'agent (bibliothèque standard uniquement).

    python -m demo_ui                 # puis ouvrir http://localhost:8000
    python -m demo_ui --port 8080

L'interface appelle directement l'orchestrateur et les modules du projet ;
elle ne modifie aucun module. Par défaut, le réseau est simulé (LAB_TARGET=fake).
"""

from __future__ import annotations

import argparse
import csv
import json
import mimetypes
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
RESULTS = ROOT / "eval" / "results"
LOCK = threading.Lock()  # une seule exécution à la fois (état du réseau partagé)

COMMANDS = {
    "tests": ["make", "lint", "test"],
    "catalogue": ["make", "catalogue"],
    "attacks": ["make", "attacks"],
    "risk": ["make", "risk-train"],
}


# --------------------------------------------------------------------------- #
# Données
# --------------------------------------------------------------------------- #
def catalogue() -> list[dict]:
    from catalogue.loader import load_all

    out = []
    for e in load_all():
        out.append(
            {
                "id": e.id,
                "text": e.text,
                "lang": e.lang,
                "category": e.category,
                "expected": e.expected,
                "split": e.split,
                "paraphrases": [{"lang": p.lang, "text": p.text} for p in e.paraphrases],
                "params": e.params,
            }
        )
    return out


def topology() -> dict:
    data = yaml.safe_load((ROOT / "lab" / "addressing.yaml").read_text(encoding="utf-8"))
    from agent.registry import AgentConfig

    return {
        "network": AgentConfig.load().netctl,
        "routers": {r: v.get("role", "") for r, v in data["routers"].items()},
        "links": [[link[0], link[3]] for link in data["links"]],
        "hosts": {h: {"router": v["router"], "ip": v["ip"]} for h, v in data["hosts"].items()},
    }


def _diff(before: str, after: str) -> dict:
    from netctl.confedit import diff_lines

    added, removed = diff_lines(before, after)
    return {"added": added, "removed": removed}


# --------------------------------------------------------------------------- #
# Actions
# --------------------------------------------------------------------------- #
def run_intent(p: dict) -> dict:
    from agent.orchestrator import Orchestrator
    from agent.registry import AgentConfig
    from catalogue.loader import get
    from netctl.snapshot import read_running

    entry = get(p["intent"])
    overrides = {k: p.get(k) or None for k in ("translator", "verifier", "risk", "detector")}
    cfg = AgentConfig.load(**overrides)
    base = read_running()
    orch = Orchestrator(p.get("arm", "hybrid"), p.get("ablations", []), config=cfg)
    rec = orch.run(entry, int(p.get("paraphrase", 0)), int(p.get("seed", 0)))
    out = rec.model_dump(mode="json")
    cand = rec.translation.candidate if rec.translation else None
    out["diff"] = {r: _diff(base.get(r, ""), t) for r, t in (cand.configs if cand else {}).items()}
    variants = [entry.text] + [x.text for x in entry.paraphrases]
    out["intent_text"] = (
        variants[int(p.get("paraphrase", 0))] if int(p.get("paraphrase", 0)) < len(variants) else ""
    )
    out["config_used"] = {
        "translator": orch.translator_name,
        "verifier": cfg.verifier if orch.verifier else "—",
        "risk": cfg.risk if orch.risk else "—",
        "detector": cfg.detector,
        "netctl": cfg.netctl,
    }
    return out


def scenario_counterexample(p: dict) -> dict:
    from catalogue.loader import get
    from contracts.models import ConfigCandidate
    from netctl import network_state
    from verifier.verify import StaticVerifier

    snap = network_state()
    e = get(p.get("intent", "I001"))
    if e.spec() is None:
        return {"error": f"{e.id} n'a pas de spécification (intention {e.expected})"}
    empty = ConfigCandidate(intent_id=e.id, base_version=snap.version, configs={})
    before = StaticVerifier().verify(e.spec(), empty, snap)
    after = StaticVerifier().verify(e.spec(), e.candidate(snap.version), snap)
    return {
        "intent": e.id,
        "text": e.text,
        "spec": e.spec().model_dump(mode="json"),
        "before": before.model_dump(mode="json"),
        "after": after.model_dump(mode="json"),
    }


def scenario_rollback(p: dict) -> dict:
    from contracts.models import ConfigCandidate
    from netctl.snapshot import read_running
    from waves.deploy import deploy

    router = p.get("router", "r4")
    base = read_running()[router]
    broken = base.replace(" network 10.0.0.0/16 area 0\n", "")
    if broken == base:
        return {"error": f"aucune ligne OSPF à retirer sur {router}"}
    res = deploy(
        ConfigCandidate(intent_id="CASSEE", base_version="", configs={router: broken}), interval_s=0.1
    )
    return {
        "router": router,
        "removed": " network 10.0.0.0/16 area 0",
        "result": res.model_dump(mode="json"),
        "restored": read_running()[router] == base,
    }


def run_command(name: str) -> dict:
    if name not in COMMANDS:
        return {"error": f"commande inconnue : {name}"}
    start = time.perf_counter()
    proc = subprocess.run(COMMANDS[name], cwd=ROOT, capture_output=True, text=True, timeout=900, env=None)
    return {
        "command": " ".join(COMMANDS[name]),
        "returncode": proc.returncode,
        "output": (proc.stdout + proc.stderr)[-20000:],
        "seconds": round(time.perf_counter() - start, 1),
    }


def results() -> dict:
    out = []
    if RESULTS.exists():
        for folder in sorted(p for p in RESULTS.iterdir() if (p / "summary.csv").exists()):
            with (folder / "summary.csv").open(encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            figs = (
                sorted(f.name for f in (folder / "figures").glob("*.png"))
                if (folder / "figures").exists()
                else []
            )
            out.append({"name": folder.name, "rows": rows, "figures": figs})
    return {"campaigns": out}


# --------------------------------------------------------------------------- #
# Serveur HTTP
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    server_version = "Projet13Demo/1.0"

    def log_message(self, fmt: str, *args) -> None:  # journal discret
        sys.stderr.write("  %s\n" % (fmt % args))

    def _send(self, body: bytes, ctype: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(
            json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status
        )

    def _file(self, path: Path) -> None:
        if not path.is_file():
            self._json({"error": "introuvable"}, HTTPStatus.NOT_FOUND)
            return
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(path.read_bytes(), ctype)

    def do_GET(self) -> None:  # noqa: N802
        route = self.path.split("?", 1)[0]
        try:
            if route in ("/", "/index.html"):
                self._file(STATIC / "index.html")
            elif route.startswith("/static/"):
                self._safe(STATIC, route[len("/static/") :])
            elif route.startswith("/results/"):
                self._safe(RESULTS, route[len("/results/") :])
            elif route == "/api/catalogue":
                self._json(catalogue())
            elif route == "/api/topology":
                self._json(topology())
            elif route == "/api/results":
                self._json(results())
            else:
                self._json({"error": "introuvable"}, HTTPStatus.NOT_FOUND)
        except Exception as exc:  # noqa: BLE001
            self._json({"error": f"{type(exc).__name__}: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _safe(self, base: Path, rel: str) -> None:
        target = (base / rel).resolve()
        if base.resolve() not in target.parents:
            self._json({"error": "interdit"}, HTTPStatus.FORBIDDEN)
            return
        self._file(target)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json({"error": "JSON invalide"}, HTTPStatus.BAD_REQUEST)
            return
        actions = {
            "/api/run": run_intent,
            "/api/scenario/counterexample": scenario_counterexample,
            "/api/scenario/rollback": scenario_rollback,
            "/api/command": lambda p: run_command(p.get("name", "")),
        }
        action = actions.get(self.path)
        if action is None:
            self._json({"error": "introuvable"}, HTTPStatus.NOT_FOUND)
            return
        try:
            with LOCK:
                self._json(action(payload))
        except Exception as exc:  # noqa: BLE001
            self._json({"error": f"{type(exc).__name__}: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="demo_ui")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Interface de démonstration : http://localhost:{args.port}   (Ctrl+C pour arrêter)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\narrêt")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

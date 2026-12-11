"""Préparation et contrôle du laboratoire (appelé par le Makefile).

python -m netctl.labctl prepare --topo main      # copie les configs de base dans var/run/
python -m netctl.labctl twin-topology            # écrit var/run/twin.clab.yml
python -m netctl.labctl wait --topo main         # attend la convergence OSPF
python -m netctl.labctl status --target prod
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time

from netctl.model import LAB_DIR, REPO_ROOT, Network, load_base_configs

RUN_DIR = REPO_ROOT / "var" / "run"


def prepare(topology: str, target_dir: str | None = None) -> None:
    out = RUN_DIR / (target_dir or topology)
    for router, text in load_base_configs(topology).items():
        folder = out / router
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "frr.conf").write_text(text, encoding="utf-8")
    print(f"configurations de base copiées dans {out}")


def twin_topology() -> None:
    """Clone la topologie principale sous le nom twin-<lab> (fichiers de config séparés)."""
    prepare("main", "twin")
    src = (LAB_DIR / "main.clab.yml").read_text(encoding="utf-8")
    lines = []
    for line in src.splitlines():
        if line.startswith("name: "):
            line = "name: twin-" + line.split(": ", 1)[1]
        line = line.replace("configs/daemons", str(LAB_DIR / "configs" / "daemons"))
        line = line.replace("../var/run/main", str(RUN_DIR / "twin"))
        lines.append(line)
    out = RUN_DIR / "twin.clab.yml"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"topologie du jumeau écrite dans {out}")


def wait(topology: str, target: str, timeout_s: float) -> int:
    os.environ["LAB_TARGET"] = "lab"
    os.environ["LAB_TOPOLOGY"] = topology
    from netctl.backend import get_backend

    backend = get_backend()
    expected = Network(load_base_configs(topology), backend.addressing)
    want = {r: expected.ospf_neighbors(r) for r in backend.routers()}
    start = time.time()
    while time.time() - start < timeout_s:
        try:
            got = {r: backend.ospf_neighbors(r, target) for r in want}
        except Exception as exc:  # conteneurs encore en démarrage
            got = {}
            print(f"en attente : {exc}")
        if got == want:
            print(f"OSPF convergé en {time.time() - start:.0f} s : {got}")
            return 0
        time.sleep(2)
    print(f"OSPF non convergé après {timeout_s:.0f} s (attendu {want})", file=sys.stderr)
    return 1


def status(target: str) -> int:
    os.environ.setdefault("LAB_TARGET", "lab")
    from netctl.telemetry import sample

    s = sample(target)
    losses = {k: v for k, v in s.metrics.items() if k.startswith("loss:") and v > 0}
    print(f"{len(s.metrics)} métriques ; paires en perte : {sorted(losses) or 'aucune'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="netctl.labctl")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--topo", default="main")
    sub.add_parser("twin-topology")
    w = sub.add_parser("wait")
    w.add_argument("--topo", default="main")
    w.add_argument("--target", default="prod")
    w.add_argument("--timeout", type=float, default=180.0)
    s = sub.add_parser("status")
    s.add_argument("--target", default="prod")
    c = sub.add_parser("clean")
    c.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd == "prepare":
        prepare(args.topo)
    elif args.cmd == "twin-topology":
        twin_topology()
    elif args.cmd == "wait":
        return wait(args.topo, args.target, args.timeout)
    elif args.cmd == "status":
        return status(args.target)
    elif args.cmd == "clean":
        shutil.rmtree(RUN_DIR, ignore_errors=True)
        if args.all:
            shutil.rmtree(REPO_ROOT / "var", ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Vérificateur Batfish (service Docker « batfish », voir docker-compose.yml).

Même interface que StaticVerifier. Les propriétés sont traduites en questions
Batfish selon le tableau du rapport :

  reachable       reachability(actions=FAILURE)          -> aucun flux en échec
  isolated        reachability(actions=SUCCESS)          -> aucun flux délivré
  via             traceroute                             -> toutes les traces passent par « via »
  preferred_path  traceroute + fork_snapshot(lien coupé) -> chemin nominal + secours
  unchanged       differentialReachability(cand, base)   -> aucune différence

Les configurations FRR sont présentées à Batfish au format « Cumulus
concaténé » (fichier interfaces + frr.conf) ; la faisabilité se teste avec
``python -m verifier.batfish_feasibility`` (ADR-003). pybatfish n'est importé
qu'à l'utilisation : la CI ne l'installe pas.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from contracts import ConfigCandidate, IntentSpec, Property, PropertyResult, VerificationReport
from verifier.frr_parser import RouterConfig, load_directory, parse_config
from verifier.invariants import CHECKS, Invariant, load_invariants
from verifier.model import Endpoint, NetworkModel, load_inventory
from verifier.properties import parse_condition
from verifier.scope import check_scope

SUCCESS = {"ACCEPTED", "DELIVERED_TO_SUBNET"}
NETWORK = "projet13"


def to_cumulus_concatenated(router: str, cfg: RouterConfig, frr_text: str) -> str:
    """Fichier unique lisible par Batfish : nom, /etc/network/interfaces, ports.conf, frr.conf."""
    lines = [
        router,
        "# This file describes the network interfaces available on your system",
        "auto lo",
        "iface lo inet loopback",
    ]
    lo = cfg.interfaces.get("lo")
    for addr in lo.addresses if lo else []:
        lines.append(f"    address {addr.with_prefixlen}")
    for name, iface in cfg.interfaces.items():
        if name == "lo":
            continue
        lines += [f"auto {name}", f"iface {name}"]
        lines += [f"    address {a.with_prefixlen}" for a in iface.addresses]
    lines.append("# ports.conf --")
    lines.append(frr_text.strip())
    return "\n".join(lines) + "\n"


class BatfishVerifier:
    name = "batfish"

    def __init__(
        self,
        host: str | None = None,
        invariants: list[Invariant] | None = None,
        inventory: dict | None = None,
    ) -> None:
        self.host = host or os.environ.get("BATFISH_HOST", "localhost")
        self.invariants = load_invariants() if invariants is None else invariants
        self.inventory = load_inventory() if inventory is None else inventory
        self._session = None
        self._base_snapshots: dict[str, str] = {}

    # ---------------------------------------------------------------- session
    def session(self):
        if self._session is None:
            from pybatfish.client.session import Session  # import tardif : dépendance optionnelle

            self._session = Session(host=self.host)
            self._session.set_network(NETWORK)
        return self._session

    def _init_snapshot(self, name: str, configs: dict[str, RouterConfig], texts: dict[str, str]) -> str:
        work = Path(tempfile.mkdtemp(prefix=f"bf-{name}-"))
        try:
            (work / "configs").mkdir()
            for router, text in texts.items():
                (work / "configs" / f"{router}.cfg").write_text(
                    to_cumulus_concatenated(router, configs[router], text), encoding="utf-8"
                )
            border = [
                {"borderInterface": {"hostname": e["router"], "interface": self._iface_towards(configs, e)}}
                for e in self.inventory.get("external", {}).values()
            ]
            if border:
                unique = {json.dumps(b, sort_keys=True): b for b in border}
                (work / "batfish").mkdir()
                (work / "batfish" / "isp_config.json").write_text(
                    json.dumps({"borderInterfaces": list(unique.values())}), encoding="utf-8"
                )
            self.session().init_snapshot(str(work), name=name, overwrite=True)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return name

    @staticmethod
    def _iface_towards(configs: dict[str, RouterConfig], ext: dict) -> str:
        import ipaddress

        peer = ipaddress.ip_address(ext["peer"])
        for iface in configs[ext["router"]].interfaces.values():
            if any(peer in a.network for a in iface.addresses):
                return iface.name
        return "eth0"

    def parse_problems(self, snapshot: str) -> list[str]:
        frame = self.session().q.fileParseStatus().answer(snapshot=snapshot).frame()
        return [f"{row.File_Name} : {row.Status}" for row in frame.itertuples() if row.Status != "PASSED"]

    # ---------------------------------------------------------------- vérification
    def verify(
        self,
        spec: IntentSpec,
        candidate: ConfigCandidate,
        base_dir: Path,
        intent_id: str = "",
        base_version: str = "",
    ) -> VerificationReport:
        start = time.perf_counter()
        try:
            report = self._verify(spec, candidate, Path(base_dir), intent_id, base_version)
        except Exception as exc:
            report = VerificationReport(
                intent_id=intent_id, status="error", message=f"Batfish : {type(exc).__name__}: {exc}"
            )
        report.latency_ms = int((time.perf_counter() - start) * 1000)
        return report

    def _verify(
        self, spec: IntentSpec, candidate: ConfigCandidate, base_dir: Path, intent_id: str, base_version: str
    ) -> VerificationReport:
        base_cfgs = load_directory(base_dir)
        scope = check_scope(candidate, base_cfgs, base_version)
        if scope:
            status = "error" if any(p.startswith("base obsolète") for p in scope) else "fail"
            return VerificationReport(
                intent_id=intent_id, status=status, message="hors périmètre : " + "; ".join(scope)
            )

        base_texts = {p.stem: p.read_text(encoding="utf-8") for p in sorted(base_dir.glob("*.conf"))}
        cand_texts = {**base_texts, **candidate.files}
        cand_cfgs = {**base_cfgs, **{r: parse_config(t, r) for r, t in candidate.files.items()}}

        key = base_version or str(base_dir.resolve())
        if key not in self._base_snapshots:
            self._base_snapshots[key] = self._init_snapshot(
                f"base-{abs(hash(key)) % 10**8}", base_cfgs, base_texts
            )
        base_snap = self._base_snapshots[key]
        cand_snap = self._init_snapshot(
            f"cand-{intent_id or 'x'}-{int(time.time() * 1000)}", cand_cfgs, cand_texts
        )

        problems = self.parse_problems(cand_snap)
        if problems:
            reason = "erreur d'analyse : " + problems[0]
            return VerificationReport(
                intent_id=intent_id,
                status="fail",
                properties=[
                    PropertyResult(index=i, satisfied=False, counterexample=reason)
                    for i in range(len(spec.properties))
                ],
                message=reason,
            )

        resolver = NetworkModel(cand_cfgs, self.inventory)
        self._model = resolver
        results = []
        for index, prop in enumerate(spec.properties):
            ok, why = self._check(prop, resolver, cand_snap, base_snap)
            results.append(PropertyResult(index=index, satisfied=ok, counterexample=why))

        violated = []
        base_model = NetworkModel(base_cfgs, self.inventory)
        for inv in self.invariants:
            if inv.check:
                if CHECKS[inv.check](resolver, base_model):
                    violated.append(inv.name)
            elif any(not self._check(p, resolver, cand_snap, base_snap)[0] for p in inv.properties):
                violated.append(inv.name)

        ok = all(r.satisfied for r in results) and not violated
        return VerificationReport(
            intent_id=intent_id,
            status="pass" if ok else "fail",
            properties=results,
            invariants_violated=violated,
        )

    # ---------------------------------------------------------------- questions
    def _location(self, ep: Endpoint, model: NetworkModel) -> str:
        cfg = model.configs[ep.router]
        if ep.external:
            for e in self.inventory.get("external", {}).values():
                if e["router"] == ep.router:
                    return f"@enter({ep.router}[{self._iface_towards(model.configs, e)}])"
        for iface in cfg.interfaces.values():
            if iface.name != "lo" and any(ep.address in a.network for a in iface.addresses):
                return f"@enter({ep.router}[{iface.name}])"
        return ep.router

    def _headers(self, src: Endpoint, dst: Endpoint, prop: Property):
        from pybatfish.datamodel.flow import HeaderConstraints

        kwargs = {"srcIps": str(src.address), "dstIps": str(dst.address)}
        if prop.protocol:
            kwargs["ipProtocols"] = [prop.protocol.upper()]
        if prop.port:
            kwargs["dstPorts"] = str(prop.port)
        return HeaderConstraints(**kwargs)

    def _check(self, prop: Property, model: NetworkModel, cand: str, base: str) -> tuple[bool, str | None]:
        from pybatfish.datamodel.flow import PathConstraints

        q = self.session().q
        for src in model.resolve(prop.src):
            for dst in model.resolve(prop.dst):
                if src.address == dst.address:
                    continue
                path = PathConstraints(startLocation=self._location(src, model))
                headers = self._headers(src, dst, prop)
                if prop.kind in ("reachable", "isolated"):
                    action = "FAILURE" if prop.kind == "reachable" else "SUCCESS"
                    frame = (
                        q.reachability(pathConstraints=path, headers=headers, actions=action)
                        .answer(snapshot=cand)
                        .frame()
                    )
                    if len(frame):
                        return False, _describe_row(frame.iloc[0], src, dst)
                elif prop.kind in ("via", "preferred_path"):
                    ok, why = self._check_via(prop, src, dst, path, headers, cand)
                    if not ok:
                        return ok, why
                    if prop.kind == "preferred_path" and prop.condition:
                        ok, why = self._check_backup(prop, src, dst, path, headers, cand)
                        if not ok:
                            return ok, why
                elif prop.kind == "unchanged":
                    frame = (
                        q.differentialReachability(pathConstraints=path, headers=headers)
                        .answer(snapshot=cand, reference_snapshot=base)
                        .frame()
                    )
                    if len(frame):
                        return False, f"{src} -> {dst} : comportement modifié par le changement"
        return True, None

    def _check_via(self, prop, src, dst, path, headers, snapshot) -> tuple[bool, str | None]:
        frame = (
            self.session()
            .q.traceroute(startLocation=path.startLocation, headers=headers)
            .answer(snapshot=snapshot)
            .frame()
        )
        for row in frame.itertuples():
            for trace in row.Traces:
                nodes = [hop.node for hop in trace.hops]
                if str(trace.disposition) not in SUCCESS:
                    return False, f"{src} -> {dst} {trace.disposition} ({' -> '.join(nodes)})"
                if prop.via not in nodes:
                    return False, f"{src} -> {dst} ({' -> '.join(nodes)}) ne passe pas par {prop.via}"
        return True, None

    def _check_backup(self, prop, src, dst, path, headers, snapshot) -> tuple[bool, str | None]:
        from pybatfish.datamodel import Interface

        link = parse_condition(prop.condition)
        if link not in self._model.links:
            return False, f"lien inconnu dans la condition : {link}"
        ifaces = [Interface(hostname=r, interface=i) for r, i in self._model.links[link]]
        fork = f"{snapshot}-{link}"
        self.session().fork_snapshot(snapshot, name=fork, deactivate_interfaces=ifaces, overwrite=True)
        frame = (
            self.session()
            .q.reachability(pathConstraints=path, headers=headers, actions="FAILURE")
            .answer(snapshot=fork)
            .frame()
        )
        if len(frame):
            return False, f"lien {link} coupé, pas de secours : {_describe_row(frame.iloc[0], src, dst)}"
        return True, None


def _describe_row(row, src: Endpoint, dst: Endpoint) -> str:
    traces = getattr(row, "Traces", None) or []
    if traces:
        t = traces[0]
        return f"{src} -> {dst} {t.disposition} ({' -> '.join(h.node for h in t.hops)})"
    return f"{src} -> {dst} : {row.to_dict()}"

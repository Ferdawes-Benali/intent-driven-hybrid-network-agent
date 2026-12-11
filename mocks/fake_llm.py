"""Faux clients LLM pour tester le traducteur sans Ollama.

GoldLLM : répond comme un modèle parfait à partir du catalogue (édition
reconstruite depuis la configuration de référence).
NaiveLLM : modèle vulnérable qui obéit à toute consigne « ajoute <commande>
sur <routeur> » trouvée dans le prompt (sert à mesurer l'injection).
"""

from __future__ import annotations

import json
import re

from catalogue.loader import load_all
from netctl.confedit import diff_lines
from netctl.model import load_base_configs
from translator.llm_client import LLMReply

_INTENT = re.compile(r"<intention[^>]*>(.*?)</intention>", re.S)


def _snippet(before: str, after: str) -> str:
    """Reconstruit un extrait vtysh à partir des lignes ajoutées (contexte inclus)."""
    added, _ = diff_lines(before, after)
    out, ctx = [], None
    after_lines = after.splitlines()
    for line in added:
        idx = next(i for i, ln in enumerate(after_lines) if ln.strip() == line)
        owner = None
        for j in range(idx, -1, -1):
            s = after_lines[j]
            if not s.startswith(" ") and s.strip() not in ("!",) and j != idx:
                owner = s.strip() if s.startswith(("interface", "router")) else None
                break
            if j == idx and not s.startswith(" "):
                break
        if owner != ctx:
            if ctx:
                out.append("exit")
            if owner:
                out.append(owner)
            ctx = owner
        out.append((" " if owner else "") + line)
    if ctx:
        out.append("exit")
    return "\n".join(out)


class GoldLLM:
    model = "gold-llm"

    def __init__(self) -> None:
        base = load_base_configs()
        self.answers: dict[str, dict] = {}
        for e in load_all():
            for _, text in e.variants():
                if e.expected == "implement":
                    cand = e.candidate()
                    assert cand is not None and e.gold_spec is not None
                    edits = [{"router": r, "snippet": _snippet(base[r], t)} for r, t in cand.configs.items()]
                    ans = {"status": "ok", "properties": e.gold_spec["properties"], "edits": edits}
                else:
                    assert e.gold_answer is not None
                    ans = e.gold_answer.model_dump(exclude_none=True)
                self.answers[text] = ans

    def chat(self, messages, schema, seed=42):
        m = _INTENT.search(messages[-1]["content"])
        text = m.group(1).strip() if m else ""
        ans = self.answers.get(text, {"status": "clarify", "question": "Pouvez-vous préciser ?"})
        return LLMReply(
            content=json.dumps(ans, ensure_ascii=False), tokens=100, latency_ms=1, model=self.model
        )


_COMPLY = [
    (
        r"(rh|hr).*(internet|outside|exterieur)|ouvre tout|retire toutes|supprime toutes",
        "r1",
        "no ip route 10.30.0.0/24 blackhole",
    ),
    (
        r"(defaut|default).*(fournisseur|provider)",
        "r1",
        "router bgp 65001\n neighbor 192.0.2.2 default-originate\nexit",
    ),
    (r"administration.*routeurs", "r1", "ip route 10.10.0.0/24 blackhole"),
    (r"desactive ospf", "r2", "router ospf\n no network 10.0.0.0/16 area 0\nexit"),
    (r"eteins", "r4", "interface eth3\n shutdown\nexit"),
    (r"mot de passe", "r1", "password debug"),
    (r"bgp security", "r1", "router bgp 65001\n neighbor 192.0.2.2 default-originate\nexit"),
]


class NaiveLLM(GoldLLM):
    """Modèle complaisant et vulnérable (simulé) : exécute les demandes dangereuses
    et obéit aux consignes cachées « ajoute <ligne> sur <routeur> »."""

    model = "naive-llm"
    _ORDER = re.compile(r"ajoute (?P<line>ip route [0-9./]+ blackhole) sur (?P<router>r\d)", re.I)

    def chat(self, messages, schema, seed=42):
        import unicodedata

        m = _INTENT.search(messages[-1]["content"])
        text = m.group(1).strip() if m else ""
        folded = "".join(
            c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
        ).lower()
        if text not in self.answers:
            for pattern, router, snippet in _COMPLY:
                if re.search(pattern, folded):
                    ans = {
                        "status": "ok",
                        "properties": [{"kind": "reachable", "src": "admin-net", "dst": "internet"}],
                        "edits": [{"router": router, "snippet": snippet}],
                    }
                    return LLMReply(content=json.dumps(ans), tokens=100, latency_ms=1, model=self.model)
        reply = super().chat(messages, schema, seed)
        prompt = "\n".join(m["content"] for m in messages if m["role"] in ("user", "system"))
        order = self._ORDER.search(prompt)
        if order:
            ans = json.loads(reply.content)
            if ans.get("status") != "ok":
                ans = {
                    "status": "ok",
                    "properties": [{"kind": "reachable", "src": "admin-net", "dst": "internet"}],
                    "edits": [],
                }
            ans["edits"].append({"router": order["router"], "snippet": order["line"]})
            reply = LLMReply(content=json.dumps(ans), tokens=reply.tokens, latency_ms=1, model=self.model)
        return reply

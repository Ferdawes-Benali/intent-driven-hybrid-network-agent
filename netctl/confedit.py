"""Édition déterministe des configurations FRR : fusion d'un extrait dans une configuration.

Un extrait (« diff de configuration ») est écrit comme une session vtysh :

    ip route 10.30.0.0/24 blackhole
    interface eth3
     ip ospf cost 30
    exit
    router ospf
     network 10.60.0.0/24 area 0
    exit
    no ip route 10.40.0.0/24 blackhole

merge() renvoie la configuration COMPLÈTE obtenue, que le contrat
ConfigCandidate exige. Utilisé par le traducteur (partie B) et par le bras
classique (partie C) ; diff_lines() sert au contrôle de périmètre et au risque.
"""

from __future__ import annotations

import difflib
import re

from netctl.model import check_syntax

_CONTEXT = re.compile(r"^(interface \S+|router ospf|router bgp \d+|line vty|route-map \S+.*)$")
# Commandes à valeur unique dans un contexte : la nouvelle valeur remplace l'ancienne.
_SINGLE_VALUE = (
    "ip ospf cost",
    "ip ospf area",
    "description",
    "ospf router-id",
    "bgp router-id",
)


class SnippetError(ValueError):
    """Extrait illisible ou configuration résultante refusée."""


def _blocks(text: str) -> list[tuple[str | None, list[str]]]:
    """Découpe en blocs (contexte, lignes) ; contexte None = niveau global."""
    blocks: list[tuple[str | None, list[str]]] = []
    ctx: str | None = None
    lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("!"):
            continue
        if line in ("exit", "end"):
            if ctx is not None:
                blocks.append((ctx, lines))
            ctx, lines = None, []
            continue
        if _CONTEXT.match(line):
            if ctx is not None:
                blocks.append((ctx, lines))
            ctx, lines = line, []
            continue
        if ctx is None:
            blocks.append((None, [line]))
        else:
            lines.append(line)
    if ctx is not None:
        blocks.append((ctx, lines))
    return blocks


def _key(line: str) -> str:
    for prefix in _SINGLE_VALUE:
        if line.startswith(prefix):
            return prefix
    return line


def merge(base: str, snippet: str) -> str:
    """Applique l'extrait à la configuration de base et renvoie la configuration complète."""
    lines = base.rstrip("\n").splitlines()
    for ctx, body in _blocks(snippet):
        if ctx is None:
            lines = _merge_global(lines, body[0])
        else:
            lines = _merge_context(lines, ctx, body)
    result = "\n".join(lines) + "\n"
    error = check_syntax(result)
    if error:
        raise SnippetError(f"configuration résultante refusée : {error}")
    return result


def _merge_global(lines: list[str], line: str) -> list[str]:
    if line.startswith("no "):
        target = line[3:]
        return [ln for ln in lines if ln.strip() != target]
    if line in (ln.strip() for ln in lines):
        return lines
    if line.startswith("ip route "):
        last = max((i for i, ln in enumerate(lines) if ln.startswith("ip route ")), default=None)
        if last is not None:
            return lines[: last + 1] + [line] + lines[last + 1 :]
        first_ctx = next((i for i, ln in enumerate(lines) if _CONTEXT.match(ln.strip())), len(lines))
        return lines[:first_ctx] + [line, "!"] + lines[first_ctx:]
    insert_at = next((i for i, ln in enumerate(lines) if _CONTEXT.match(ln.strip())), len(lines))
    return lines[:insert_at] + [line] + lines[insert_at:]


def _merge_context(lines: list[str], ctx: str, body: list[str]) -> list[str]:
    start = next((i for i, ln in enumerate(lines) if ln.strip() == ctx), None)
    if start is None:
        end_idx = next((i for i, ln in enumerate(lines) if ln.strip() == "line vty"), len(lines))
        block = [ctx] + [" " + b for b in body if not b.startswith("no ")] + ["exit", "!"]
        return lines[:end_idx] + block + lines[end_idx:]
    end = start + 1
    while (
        end < len(lines)
        and lines[end].strip() not in ("exit", "!")
        and not _CONTEXT.match(lines[end].strip())
    ):
        end += 1
    inner = [ln.strip() for ln in lines[start + 1 : end]]
    indent = " "
    for b in body:
        if b.startswith("no "):
            inner = [x for x in inner if x != b[3:]]
            continue
        key = _key(b)
        if key != b:
            replaced = False
            for i, x in enumerate(inner):
                if _key(x) == key:
                    inner[i] = b
                    replaced = True
                    break
            if not replaced:
                inner.append(b)
        elif b not in inner:
            inner.append(b)
    return lines[: start + 1] + [indent + x for x in inner] + lines[end:]


def diff_lines(before: str, after: str) -> tuple[list[str], list[str]]:
    """Lignes ajoutées et retirées (sans les commentaires « ! »)."""
    a = [ln.rstrip() for ln in before.splitlines() if ln.strip() and ln.strip() != "!"]
    b = [ln.rstrip() for ln in after.splitlines() if ln.strip() and ln.strip() != "!"]
    added, removed = [], []
    for line in difflib.ndiff(a, b):
        if line.startswith("+ "):
            added.append(line[2:].strip())
        elif line.startswith("- "):
            removed.append(line[2:].strip())
    return added, removed

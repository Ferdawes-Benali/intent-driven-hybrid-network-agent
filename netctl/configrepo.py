"""Versionnage des configurations du réseau dans un dépôt Git local.

Le dépôt d'état (var/state/<topologie>-<cible>/) est distinct du dépôt du
projet : il n'est jamais poussé et il est ignoré par .gitignore. Le retour
arrière est un retour à un commit de ce dépôt.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from netctl.model import REPO_ROOT

_IDENTITY = ["-c", "user.name=netctl", "-c", "user.email=netctl@localhost"]
_CACHE: dict[str, ConfigRepo] = {}


class CommitNotFoundError(LookupError):
    """Commit de retour absent : aucune modification du réseau."""


class ConfigRepo:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        if not (self.root / ".git").exists():
            self._git("init", "-q")
            self._git("commit", "-q", "--allow-empty", "-m", "init")

    def _git(self, *args: str) -> str:
        proc = subprocess.run(
            ["git", *_IDENTITY, *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} : {proc.stderr.strip()}")
        return proc.stdout

    def commit(self, configs: dict[str, str], message: str) -> str:
        for old in self.root.glob("*.conf"):
            if old.stem not in configs:
                old.unlink()
        for router, text in configs.items():
            (self.root / f"{router}.conf").write_text(text, encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-q", "--allow-empty", "-m", message)
        return self.head()

    def head(self) -> str:
        return self._git("rev-parse", "--short=7", "HEAD").strip()

    def exists(self, commit: str) -> bool:
        if not commit:
            return False
        proc = subprocess.run(
            ["git", "cat-file", "-e", f"{commit}^{{commit}}"],
            cwd=self.root,
            capture_output=True,
            check=False,
        )
        return proc.returncode == 0

    def read(self, commit: str) -> dict[str, str]:
        if not self.exists(commit):
            raise CommitNotFoundError(f"commit de retour absent : {commit!r}")
        names = self._git("ls-tree", "--name-only", commit).split()
        return {Path(n).stem: self._git("show", f"{commit}:{n}") for n in names if n.endswith(".conf")}

    def log(self, limit: int = 20) -> list[str]:
        return self._git("log", f"-{limit}", "--format=%h %s").splitlines()


def repo_for(topology: str, target: str) -> ConfigRepo:
    key = f"{topology}-{target}"
    if key not in _CACHE:
        base = os.environ.get("NETCTL_STATE_DIR")
        root = Path(base) if base else REPO_ROOT / "var" / "state"
        _CACHE[key] = ConfigRepo(root / key)
    return _CACHE[key]


def temporary_repo(prefix: str = "netctl-") -> ConfigRepo:
    return ConfigRepo(Path(tempfile.mkdtemp(prefix=prefix)))


def reset_cache(path: Optional[Path] = None) -> None:
    _CACHE.clear()
    if path is not None:
        os.environ["NETCTL_STATE_DIR"] = str(path)

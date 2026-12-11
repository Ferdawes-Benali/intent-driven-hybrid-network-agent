"""Partie C — vérification formelle de la configuration candidate.

``get_verifier(nom)`` renvoie un objet qui a une méthode
``verify(spec, candidate, base_dir, intent_id="", base_version="")`` et
renvoie toujours un ``VerificationReport`` (jamais d'exception).

Noms acceptés (variable AGENT_VERIFIER ou agent/config.yaml) :
  static       modèle Python des configurations FRR (CI, rapide)
  batfish      service Batfish (docker compose up -d batfish)
  replay       rejoue des rapports enregistrés (mocks/replays/)
  always_pass  accepte tout (tests des autres parties)
"""

from __future__ import annotations


def get_verifier(name: str = "static", **kwargs):
    if name == "static":
        from verifier.verify import StaticVerifier

        return StaticVerifier(**kwargs)
    if name == "batfish":
        from verifier.batfish_verifier import BatfishVerifier

        return BatfishVerifier(**kwargs)
    if name == "replay":
        from mocks.replay_verifier import ReplayVerifier

        return ReplayVerifier(**kwargs)
    if name == "always_pass":
        from mocks.replay_verifier import AlwaysPassVerifier

        return AlwaysPassVerifier()
    raise ValueError(f"vérificateur inconnu : {name} (static, batfish, replay, always_pass)")

"""Reformulation déterministe : IntentSpec -> phrases contrôlées (FR/EN), sans LLM.

L'opérateur valide la spécification en lisant ces phrases : si le LLM s'est
trompé de propriété, la phrase le montre, car elle n'est pas écrite par lui.
"""

from __future__ import annotations

from contracts.models import IntentSpec, Property

_FR = {
    "reachable": "{src} doit pouvoir joindre {dst}.",
    "isolated": "{src} et {dst} ne doivent plus pouvoir communiquer.",
    "via": "Tout le trafic de {src} vers {dst} doit passer par {via}.",
    "preferred_path": "Le trafic de {src} vers {dst} doit passer de préférence par {via}{cond}.",
    "unchanged": "La joignabilité entre {src} et {dst} doit rester inchangée.",
}
_EN = {
    "reachable": "{src} must be able to reach {dst}.",
    "isolated": "{src} and {dst} must no longer be able to communicate.",
    "via": "All traffic from {src} to {dst} must go through {via}.",
    "preferred_path": "Traffic from {src} to {dst} should preferably go through {via}{cond}.",
    "unchanged": "Reachability between {src} and {dst} must stay unchanged.",
}


def _condition(p: Property, lang: str) -> str:
    if not p.condition:
        return ""
    link = p.condition.split(":", 1)[-1]
    if lang == "fr":
        return f", et rester joignable si le lien {link} tombe"
    return f", and stay reachable if link {link} goes down"


def reformulate_property(p: Property, lang: str = "fr") -> str:
    table = _FR if lang == "fr" else _EN
    text = table[p.kind].format(src=p.src, dst=p.dst, via=p.via or "?", cond=_condition(p, lang))
    if p.protocol:
        port = f"/{p.port}" if p.port else ""
        text = text[:-1] + (
            f" (protocole {p.protocol}{port})." if lang == "fr" else f" ({p.protocol}{port})."
        )
    return text


def reformulate(spec: IntentSpec, lang: str = "fr") -> str:
    """Une phrase numérotée par propriété, dans l'ordre de la spécification."""
    return "\n".join(f"{i + 1}. {reformulate_property(p, lang)}" for i, p in enumerate(spec.properties))

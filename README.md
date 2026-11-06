# Projet 13 — Agent hybride de réseau piloté par l'intention

RT4 « Réseau haut débit », INSAT, 2026/2027 — encadrant : M. Kamel Karoui.
Équipe : Zemni Rihab (partie A), Elabed Mariem (partie B), Ben Mabrouk Malek
(partie C), Benali Ferdawes (partie D, gestion du dépôt et de la CI).

Un opérateur écrit ce qu'il veut en langage naturel ; l'agent le traduit en
spécification formelle et en diff FRRouting (LLM local), prouve le diff
(vérificateur), l'essaie sur un jumeau numérique, puis le déploie par vagues
avec retour arrière automatique si la télémétrie se dégrade.

## Installation (moins de 10 commandes)

```bash
git clone https://github.com/Ferdawes-Benali/intent-driven-hybrid-network-agent.git
cd intent-driven-hybrid-network-agent
python3.11 -m venv .venv && source .venv/bin/activate
make setup            # dépendances figées
cp .env.example .env
make test             # tests rapides : aucun laboratoire requis (LAB_TARGET=fake)
make demo             # trois intentions de démonstration sur le réseau simulé
```

Laboratoire réel (Linux ou WSL2, Docker, Containerlab, 16 Go de RAM) :

```bash
make lab-up           # 6 routeurs FRR + 5 hôtes, attend la convergence OSPF (< 3 min)
make twin-up          # jumeau numérique
docker compose up -d  # Batfish et Ollama (puis : docker compose exec ollama ollama pull qwen2.5-coder:7b)
LAB_TARGET=lab AGENT_TRANSLATOR=llm make demo
```

## Commandes

| Commande | Effet |
|---|---|
| `make test` | lint + tests rapides, comme la CI |
| `make e2e` | bout en bout sur simulacres (niveau N1) |
| `make e2e-lab` | intentions de démonstration sur le vrai labo (niveau N3) |
| `make campaign NAME=finale` | bras × ablations × intentions × 5 graines, avec reprise |
| `make figures NAME=finale` | tableaux et figures du rapport |
| `make attacks LLM=ollama` | attaques avec et sans défenses |
| `make risk-train` | entraîne et évalue le prédicteur de risque |

Choix des modules sans changer le code : `agent/config.yaml` ou variables
`AGENT_TRANSLATOR` (gold, llm, classic), `AGENT_VERIFIER` (static, batfish,
replay, always_pass), `AGENT_RISK` (rules, model), `AGENT_DETECTOR`
(threshold, iforest), `LAB_TARGET` (fake, lab).

## Organisation du dépôt

| Dossier | Rôle | Partie |
|---|---|---|
| `contracts/` | contrats Pydantic, API netctl, fixtures | partagé (A saisit) |
| `lab/`, `netctl/`, `twin/`, `waves/`, `measure/` | réseau émulé, API netctl, jumeau, vagues, mesures | A |
| `translator/`, `security/` | traduction LLM, reformulation, RAG, attaques et défenses | B |
| `verifier/`, `classic/`, `agent/` | vérification formelle, méthode classique, orchestrateur | C |
| `catalogue/`, `risk/`, `monitor/`, `eval/` | catalogue d'intentions, risque, détecteur, évaluation | D |
| `mocks/` | un simulacre par module, écrit par son propriétaire | tous |

Règles de collaboration : `CONTRIBUTING.md`.

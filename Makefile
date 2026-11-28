# Projet 13 — commandes communes. « make help » liste les cibles.
PYTHON ?= python3
TOPO ?= main
NAME ?= finale
ARM ?= ai_only classic hybrid
ABL ?= no_verify no_twin no_waves no_risk no_reform
SEEDS ?= 1 2 3 4 5
CLAB ?= sudo containerlab

.PHONY: help ui setup lint format test test-contracts e2e e2e-lab lab-up lab-down twin-up twin-down \
        lab-status demo campaign figures attacks risk-train catalogue clean

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-16s %s\n", $$1, $$2}'

setup: ## Installe les dépendances (versions figées)
	$(PYTHON) -m pip install -r requirements-dev.txt

lint: ## Vérifie le style (ruff), comme la CI
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

format: ## Reformate le code
	$(PYTHON) -m ruff format .
	$(PYTHON) -m ruff check --fix .

test: ## Tous les tests rapides (sans labo, sans LLM, sans Batfish), comme la CI
	$(PYTHON) -m pytest -m "not slow and not llm and not lab"

test-contracts: ## Niveau N0 : contrats et fixtures
	$(PYTHON) -m pytest tests/contracts

e2e: ## Niveau N1 : bout en bout sur simulacres
	$(PYTHON) -m pytest tests/test_e2e_mocks.py tests/agent

catalogue: ## Valide le catalogue d'intentions
	$(PYTHON) -m catalogue.validate

lab-up: ## Démarre le labo Containerlab (TOPO=main|unseen) et attend OSPF
	$(PYTHON) -m netctl.labctl prepare --topo $(TOPO)
	$(CLAB) deploy -t lab/$(TOPO).clab.yml --reconfigure
	$(PYTHON) -m netctl.labctl wait --topo $(TOPO)

lab-down: ## Arrête le labo
	$(CLAB) destroy -t lab/$(TOPO).clab.yml --cleanup

twin-up: ## Démarre le jumeau numérique (copie de la topologie principale)
	$(PYTHON) -m netctl.labctl twin-topology
	$(CLAB) deploy -t var/run/twin.clab.yml --reconfigure
	$(PYTHON) -m netctl.labctl wait --topo main --target twin

twin-down: ## Arrête le jumeau
	$(CLAB) destroy -t var/run/twin.clab.yml --cleanup

lab-status: ## Sonde le labo (pertes entre hôtes)
	LAB_TARGET=lab $(PYTHON) -m netctl.labctl status

e2e-lab: ## Niveau N3 : intentions de démonstration sur le vrai labo
	LAB_TARGET=lab $(PYTHON) -m agent demo --results var/runs/e2e-lab.jsonl

demo: ## Démonstration (simulacre par défaut ; LAB_TARGET=lab pour le vrai labo)
	$(PYTHON) -m agent demo

campaign: ## Campagne NAME=… ARM=… ABL=… SEEDS=… puis statistiques
	$(PYTHON) -m eval.run_campaign --name $(NAME) --arms $(ARM) --ablations $(ABL) --seeds $(SEEDS)
	$(PYTHON) -m eval.stats --name $(NAME)

figures: ## Régénère tableaux et figures de la campagne NAME
	$(PYTHON) -m eval.figures --name $(NAME)

attacks: ## Campagne d'attaques avec et sans défenses (LLM=naive|ollama)
	$(PYTHON) -m security.run_attacks --llm $(or $(LLM),naive)

risk-train: ## Entraîne puis évalue le prédicteur de risque appris
	$(PYTHON) -m risk.model train
	$(PYTHON) -m risk.model evaluate

ui: ## Interface web de démonstration (http://localhost:8000)
	$(PYTHON) -m demo_ui

clean: ## Supprime l'état local (var/), les caches
	$(PYTHON) -m netctl.labctl clean --all
	rm -rf .pytest_cache .ruff_cache

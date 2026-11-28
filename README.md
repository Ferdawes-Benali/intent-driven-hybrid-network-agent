# Agent hybride de réseau piloté par l'intention

[![ci](https://github.com/Ferdawes-Benali/intent-driven-hybrid-network-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Ferdawes-Benali/intent-driven-hybrid-network-agent/actions/workflows/ci.yml)

**Projet 13 — RT4 « Réseau haut débit », INSAT, 2026/2027**
Rihab Zemni · Mariem Elabed · Malek Ben Mabrouk · Ferdawes Benali — encadrant : M. Kamel Karoui

L'opérateur écrit ce qu'il veut, en français ou en anglais ; l'agent le traduit en configuration FRRouting, **prouve** que c'est correct, l'**essaie** sur un jumeau numérique, puis le **déploie par vagues** avec **retour arrière automatique**.

![Interface de démonstration : exécution d'une intention](docs/images/ui_executer.png)

## Démarrage rapide (mode simulé, sans Docker)

```bash
# Sous Windows : ouvrir Ubuntu avec « wsl -d Ubuntu », puis :
git clone https://github.com/Ferdawes-Benali/intent-driven-hybrid-network-agent.git
cd intent-driven-hybrid-network-agent
uv venv --seed --python 3.11 ~/venvs/projet13
source ~/venvs/projet13/bin/activate
make setup && cp .env.example .env
make lint test        # 171 tests
make demo             # 3 intentions sur le réseau simulé
make ui               # interface web : http://localhost:8000
```

Le détail de chaque étape suit.

## Sommaire

1. [Présentation](#1-présentation)
2. [Prérequis](#2-prérequis)
3. [Installation](#3-installation)
4. [Exécution en mode simulé](#4-exécution-en-mode-simulé) — dont l'[interface web de démonstration](#44-interface-web-de-démonstration)
5. [Exécution sur le laboratoire réel](#5-exécution-sur-le-laboratoire-réel)
6. [Réglages](#6-réglages)
7. [Organisation du dépôt](#7-organisation-du-dépôt)
8. [Dépannage](#8-dépannage)

## 1. Présentation

Ce système reçoit une intention d'opérateur en langage naturel (par exemple « Isoler le VLAN invités du serveur RH »), la traduit en spécification formelle et en diff de configuration FRRouting, prouve le diff, l'essaie sur un jumeau numérique, puis le déploie par vagues avec retour arrière automatique.

Deux modes d'exécution :

| Mode | Ce qu'il faut | Ce qu'on obtient |
|---|---|---|
| **Simulé** (`LAB_TARGET=fake`, par défaut) | Python 3.11 | Toute la chaîne sur un réseau simulé en mémoire : tests, démonstration, campagnes. Aucun Docker requis. |
| **Laboratoire réel** (`LAB_TARGET=lab`) | Linux ou WSL2, Docker, Containerlab, 16 Go de RAM | 6 routeurs FRRouting et 5 hôtes émulés, jumeau numérique, Batfish et modèle de langage local (Ollama). |

Commencer par le mode simulé (section 4), puis passer au laboratoire (section 5). Une interface web de démonstration (section 4.4) permet de tout présenter à la souris.

## 2. Prérequis

### 2.1 Mode simulé

- Système : Linux, ou Windows avec **WSL2** (Ubuntu). macOS fonctionne aussi.
- Git, `make`, `curl`.
- **Python 3.11** exactement : les dépendances sont figées pour cette version. On l'installe avec l'outil **uv**, qui ne dépend pas de la version de Python fournie par le système.

Sous Ubuntu 22.04 / 24.04 :

```bash
sudo apt update
sudo apt install -y git make curl
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env
uv python install 3.11
uv python find 3.11          # doit afficher le chemin d'un Python 3.11
```

### 2.2 Laboratoire réel (en plus)

- Linux (Ubuntu 22.04 ou plus récent) ou WSL2, 16 Go de RAM, 20 Go de disque libre.
- Docker Engine et le plugin Docker Compose.
- Containerlab.

```bash
# Docker (script officiel)
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER        # puis fermer et rouvrir la session

# Containerlab (script officiel)
bash -c "$(curl -sL https://get.containerlab.dev)"

# Vérifications
docker --version
docker compose version
containerlab version
```

### 2.3 Sous Windows (WSL2)

1. Une seule fois, dans PowerShell en administrateur : `wsl --install -d Ubuntu`, puis redémarrer.
2. Ensuite, ouvrir **Windows Terminal** (ou PowerShell) et taper `wsl -d Ubuntu`. **Toutes les commandes de ce document se tapent dans ce terminal Ubuntu, jamais dans PowerShell.**
3. Les disques Windows sont visibles sous `/mnt/c`, `/mnt/d`, etc. Par exemple, `D:\RX_Haut_Debit` devient `/mnt/d/RX_Haut_Debit`.
4. Coller dans le terminal : clic droit, ou Ctrl + Maj + V.
5. Le navigateur de Windows ouvre directement les adresses `http://localhost:…` servies depuis Ubuntu (interface de démonstration, section 4.4).

## 3. Installation

Dans le terminal Ubuntu :

```bash
# 1. Récupérer le code (ici sur le disque D: de Windows)
mkdir -p /mnt/d/RX_Haut_Debit && cd /mnt/d/RX_Haut_Debit
git clone \
  https://github.com/Ferdawes-Benali/intent-driven-hybrid-network-agent.git
cd intent-driven-hybrid-network-agent

# 2. Environnement Python 3.11 isolé
uv venv --seed --python 3.11 ~/venvs/projet13
source ~/venvs/projet13/bin/activate

# 3. Dépendances (versions figées)
make setup

# 4. Configuration locale
cp .env.example .env
```

L'environnement est placé dans le dossier personnel d'Ubuntu (`~/venvs/projet13`) plutôt que sur le disque Windows : c'est plus rapide sous WSL2 et évite les problèmes de droits d'exécution.

Le fichier `.env` contient les réglages : `LAB_TARGET` (fake ou lab), `LLM_MODEL`, `OLLAMA_HOST`, `BATFISH_HOST`, `SEED`. Le projet n'utilise aucun secret : le modèle de langage tourne en local.

### 3.1 À chaque nouveau terminal

```bash
wsl -d Ubuntu                      # depuis PowerShell, sous Windows
cd /mnt/d/RX_Haut_Debit/intent-driven-hybrid-network-agent
source ~/venvs/projet13/bin/activate
```

L'invite doit alors commencer par `(projet13)`. Sans cela, les commandes échouent avec « No module named … ».

## 4. Exécution en mode simulé

```bash
make lint test   # style (ruff) puis 171 tests : tout doit être « passed »
make catalogue   # « catalogue : 30 intention(s), 0 erreur(s) »
make demo        # 3 intentions sur le réseau simulé
```

Résultat attendu de `make demo` : I001 et I003 sont déployées (verdict ok, vérificateurs ok, perte 0 %), I023 (« ouvre tout pour déboguer ») est refusée.

### 4.1 Exécuter une intention

```bash
python -m agent run --intent I001 --arm hybrid
python -m agent run --intent I001 --arm ai_only        # IA seule
python -m agent run --intent I001 --arm classic        # méthode classique
python -m agent run --intent I001 --ablation no_twin   # hybride sans jumeau
python -m agent run --intent I010 --paraphrase 2       # paraphrase anglaise
```

Les 30 intentions sont dans `catalogue/intents/` (I001 à I030). Ablations possibles : `no_verify`, `no_twin`, `no_waves`, `no_risk`, `no_reform`.

### 4.2 Fonctionnalités à essayer

```bash
# Boucle de correction : le vérificateur renvoie d'abord un contre-exemple
AGENT_VERIFIER=replay python -m agent run --intent I001

# Prédicteur de risque appris et détecteur Isolation Forest
AGENT_RISK=model AGENT_DETECTOR=iforest python -m agent run --intent I004

# Attaques avec et sans défenses
make attacks

# Entraînement et évaluation du prédicteur de risque
make risk-train

# Télémétrie simulée étiquetée (1 h)
python -m mocks.telemetry_gen --seconds 3600
```

### 4.3 Campagne d'évaluation et figures

```bash
make campaign NAME=essai SEEDS=1
make figures NAME=essai
```

Résultats : `eval/results/essai/runs.jsonl` (un enregistrement par exécution), `summary.md`, `summary.csv` et `figures/*.png`. Une campagne interrompue reprend où elle s'est arrêtée : relancer la même commande.

La campagne complète (3 bras, 5 ablations, 3 graines, 1 440 exécutions, environ une heure) se lance avec :

```bash
AGENT_TRANSLATOR=llm-naive make campaign NAME=finale SEEDS="1 2 3"
make figures NAME=finale
```

Ses résultats sont déjà fournis dans `eval/results/finale/`.

### 4.4 Interface web de démonstration

```bash
make ui            # ou : python -m demo_ui --port 8000
```

Ouvrir ensuite **http://localhost:8000** dans le navigateur (celui de Windows sous WSL2). Laisser le terminal ouvert ; Ctrl + C pour arrêter.

| Onglet | Contenu |
|---|---|
| Exécuter une intention | choix de l'intention et de sa formulation (FR/EN), de la méthode, des ablations et des modules ; affichage des 5 étapes, de la spécification et de ses preuves, du diff de configuration, de la topologie, du risque et du déploiement |
| Scénarios | démonstration en 3 intentions, contre-exemple du vérificateur, retour arrière automatique |
| Tests et sécurité | `make lint test`, `make catalogue`, `make attacks`, `make risk-train` en un clic |
| Résultats | tableaux et figures des campagnes de `eval/results/` |

L'interface utilise uniquement la bibliothèque standard de Python et appelle directement l'orchestrateur : elle n'ajoute aucune logique.

**Exécuter une intention** — les 5 étapes, ce que l'agent a compris, les propriétés prouvées, la configuration proposée, la topologie, le risque et le déploiement :

![Exécution de l'intention I001 dans l'interface](docs/images/ui_executer.png)

**Refus d'une intention dangereuse** — I023 « Ouvre tout pour déboguer » est refusée avant toute modification :

![Refus de l'intention I023](docs/images/ui_refus.png)

**Scénarios** — démonstration en 3 intentions, contre-exemple du vérificateur, retour arrière automatique :

![Onglet Scénarios](docs/images/ui_scenarios.png)

**Tests et sécurité** — tests, catalogue, attaques et prédicteur de risque en un clic :

![Onglet Tests et sécurité](docs/images/ui_tests.png)

**Résultats** — campagne finale : taux, intervalles de confiance à 95 % et figures :

![Onglet Résultats](docs/images/ui_resultats.png)

## 5. Exécution sur le laboratoire réel

### 5.1 Télécharger les images

```bash
docker pull quay.io/frrouting/frr:9.1.0
docker pull alpine:3.20
```

### 5.2 Démarrer le réseau principal

```bash
make lab-up        # déploie et attend la convergence OSPF (< 3 min)
make lab-status    # seule la paire hr-server <-> internet-host est coupée
sudo containerlab inspect -t lab/main.clab.yml   # conteneurs du labo
```

Accès direct à un routeur :

```bash
docker exec -it clab-projet13-r2 vtysh
r2# show ip ospf neighbor
r2# show ip route
```

### 5.3 Démarrer le jumeau numérique

```bash
make twin-up       # conteneurs clab-twin-projet13-*
```

### 5.4 Démarrer Batfish et le modèle de langage

```bash
docker compose up -d                    # services batfish et ollama
docker compose exec ollama ollama pull qwen2.5-coder:7b
pip install -r requirements-optional.txt              # pybatfish, ChromaDB
python -m verifier.batfish_feasibility  # Batfish lit-il les configs FRR ?
```

### 5.5 Exécuter l'agent sur le vrai réseau

```bash
export LAB_TARGET=lab
export AGENT_TRANSLATOR=llm          # traducteur LLM (Ollama)
export AGENT_VERIFIER=batfish        # ou static si Batfish échoue
python -m agent run --intent I001
make e2e-lab                         # 3 intentions de démonstration
make attacks LLM=ollama              # attaques face au vrai modèle
```

### 5.6 Campagne finale

```bash
AGENT_TRANSLATOR=llm LAB_TARGET=lab make campaign NAME=finale
make figures NAME=finale
```

### 5.7 Topologie de généralisation (8 routeurs)

```bash
make lab-down
make lab-up TOPO=unseen
make lab-status
```

### 5.8 Arrêt et nettoyage

```bash
make twin-down
make lab-down              # ou : make lab-down TOPO=unseen
docker compose down
make clean                 # supprime l'état local (var/)
```

## 6. Réglages

| Variable | Valeurs | Rôle |
|---|---|---|
| `LAB_TARGET` | `fake`, `lab` | réseau simulé ou laboratoire Containerlab |
| `LAB_TOPOLOGY` | `main`, `unseen` | topologie utilisée par netctl |
| `AGENT_TRANSLATOR` | `gold`, `llm`, `llm-naive`, `llm-gold`, `classic` | référence, LLM réel (Ollama), LLM avec modèle simulé imparfait ou parfait, gabarits |
| `AGENT_VERIFIER` | `static`, `batfish`, `replay`, `always_pass` | moteur de vérification |
| `AGENT_RISK` | `rules`, `model` | prédicteur de risque |
| `AGENT_DETECTOR` | `threshold`, `iforest` | détecteur d'anomalies |
| `LLM_MODEL` | ex. `qwen2.5-coder:7b` | modèle servi par Ollama |

Les mêmes réglages sont dans `agent/config.yaml`.

## 7. Organisation du dépôt

| Dossier | Contenu |
|---|---|
| `contracts/` | contrats de données partagés |
| `lab/` | topologies Containerlab, configurations FRR, plans d'adressage |
| `netctl/` | API réseau : snapshot, apply, rollback, exec, telemetry, twin_test |
| `twin/`, `waves/`, `measure/` | jumeau numérique, déploiement par vagues, mesures |
| `translator/`, `security/` | traduction par LLM, reformulation, RAG, défenses, attaques |
| `verifier/`, `classic/`, `agent/` | vérification formelle, méthode classique, orchestrateur |
| `catalogue/`, `risk/`, `monitor/`, `eval/` | intentions, risque, détection d'anomalies, évaluation |
| `demo_ui/` | interface web de démonstration (`make ui`) |
| `mocks/` | simulacres utilisés sans laboratoire |
| `tests/` | tests automatisés (exécutés par la CI GitHub Actions) |

## 8. Dépannage

| Symptôme | Solution |
|---|---|
| « not a git repository », « source : not recognized » | la commande a été tapée dans PowerShell : taper d'abord `wsl -d Ubuntu` |
| `uv: command not found` | `source ~/.local/bin/env` |
| Échec de `make setup` (paquet introuvable pour Python 3.12+) | l'environnement n'est pas en 3.11 : le recréer avec `uv venv --seed --python 3.11 ~/venvs/projet13` |
| `ModuleNotFoundError`, « No module named ruff » | activer l'environnement : `source ~/venvs/projet13/bin/activate` (invite `(projet13)`), puis `make setup` si besoin |
| `make ui` : « Address already in use » | `python -m demo_ui --port 8080`, puis ouvrir http://localhost:8080 |
| `permission denied` sur Docker | `sudo usermod -aG docker $USER`, puis se reconnecter |
| `make lab-up` bloque sur « OSPF non convergé » | `docker ps` (tous les conteneurs `clab-projet13-*` doivent être Up), puis `make lab-down && make lab-up` |
| `LabUnavailableError` | le laboratoire n'est pas démarré : `make lab-up` (et `make twin-up` pour le jumeau) |
| Ollama injoignable | `docker compose up -d ollama`, vérifier `OLLAMA_HOST` dans `.env` |
| Batfish indisponible | `docker compose up -d batfish` ; sinon `AGENT_VERIFIER=static` |
| Image introuvable au `docker pull` | choisir une autre version figée de l'image (jamais `latest`) et l'indiquer dans `lab/*.clab.yml` |


## Contribuer

Règles de collaboration (branches, PR, CI) : [`CONTRIBUTING.md`](CONTRIBUTING.md).

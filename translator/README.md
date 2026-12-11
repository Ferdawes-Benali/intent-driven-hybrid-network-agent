# translator/ — traduction d'intention par LLM (P2)

`LLMTranslator.translate(intent, snap, feedback)` -> TranslationResult :
liste de refus, résumé réseau entre balises `<donnees_reseau>`, exemples de
réglage (`prompts/fewshot.yaml`), RAG optionnel (`rag/`), sortie JSON
contrainte (Ollama), extraits fusionnés en configurations complètes,
reformulation déterministe (`reformulate.py`), cohérence par échantillonnage.
Le LLM n'est jamais appelé pendant le déploiement ni la surveillance.
Tests sans Ollama : `pytest tests/translator` (faux modèles `mocks/fake_llm.py`).

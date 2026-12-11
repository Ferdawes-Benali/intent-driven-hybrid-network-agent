"""Déploiement par vagues avec surveillance et retour arrière automatique."""

from waves.deploy import BuiltinLossGuard, deploy, make_batches

__all__ = ["BuiltinLossGuard", "deploy", "make_batches"]

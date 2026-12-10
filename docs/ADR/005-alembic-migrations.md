# ADR 005 — Alembic pour les migrations de schéma

**Date** : 2026-08
**Statut** : Accepté

## Contexte

Le schéma PostgreSQL évolue (nouvelles tables, index, colonnes). Il faut un mécanisme versionné, réversible et testable.

## Décision

**Alembic** avec migrations numérotées (`0001` à `0007+`), exécutées au démarrage du backend via `run_migrations()`.

## Conséquences

- **Positives** : historique versionné, `downgrade()` réversible, test de cohérence schéma vs modèles (`test_schema_migrations.py`).
- **Négatives** : `fileConfig()` dans `alembic/env.py` désactive les loggers existants — résolu en ne l'appelant qu'en CLI.
- **Règle** : toute modification de schéma = une migration avec `upgrade()` ET `downgrade()` testés.

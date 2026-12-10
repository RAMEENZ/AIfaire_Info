# ADR 002 — Mistral AI pour l'extraction sémantique

**Date** : 2026-07
**Statut** : Accepté

## Contexte

Les dépêches RSS doivent être catégorisées, résumées, taguées et géolocalisées. Des règles simples ne suffisent pas pour la qualité (catégorie fine, lieu précis, résumé factuel).

## Décision

Utiliser **Mistral AI** (`open-mistral-nemo`) comme modèle principal, avec **Ollama en fallback local** et un **circuit-breaker** après N échecs définitifs.

## Conséquences

- **Positives** : extraction de qualité (catégorie, lieu, résumé, gravité), coût maîtrisé par `MAX_PRESSE_ARTICLES`.
- **Négatives** : dépendance externe (quota, disponibilité). Atténué par le circuit-breaker, le fallback Ollama, et le repli par règles.
- **Leçon** : un 429 avec `x-ratelimit-limit: 0` signifie "modèle hors palier" — le circuit s'ouvre immédiatement (pas de retry infini).

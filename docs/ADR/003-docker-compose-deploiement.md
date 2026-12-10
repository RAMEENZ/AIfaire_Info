# ADR 003 — Docker Compose + Cloudflared pour le déploiement

**Date** : 2026-07
**Statut** : Accepté

## Contexte

Le projet est auto-hébergé sur un serveur unique. Il faut un déploiement reproductible, avec reverse proxy, tunnel HTTPS et healthchecks.

## Décision

**Docker Compose** (db PostGIS, redis, backend FastAPI, frontend Next.js, nginx) + **Cloudflared** pour l'exposition HTTPS sans ouvrir de port.

## Conséquences

- **Positives** : déploiement en une commande (`deploy.sh`), rollback facile, backend non exposé (bind `127.0.0.1`), autoheal sur healthcheck.
- **Négatives** : mono-serveur (pas de HA). Acceptable pour le périmètre actuel.
- **Leçon** : chaque service a un `restart: unless-stopped` (la DB oubliée a causé un incident le 02/07/2026).

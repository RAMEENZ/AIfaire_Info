#!/usr/bin/env bash
#
# deploy.sh — déploiement idempotent de (ai)Faire Info (Docker Compose).
#
# Enchaîne : pull → build → recreate, puis REFUSE de valider le déploiement si
#   - APP_ENV n'est pas "production" (avant ET après recréation), ou
#   - un conteneur ne devient pas "healthy".
# Évite l'oubli classique d'un .env resté en APP_ENV=development.
#
# Usage :
#   ./deploy.sh                     # pull + build/recreate backend & frontend
#   ./deploy.sh backend             # ne (re)construit que le backend
#   SKIP_PULL=1 ./deploy.sh         # ne fait pas de git pull (déploie l'état local)
#   ALLOW_DEV=1  ./deploy.sh        # autorise un déploiement hors production (dev)
#
# Variables d'environnement reconnues :
#   SKIP_PULL=1   → saute l'étape git pull
#   ALLOW_DEV=1   → n'exige pas APP_ENV=production (déploiement de dev assumé)
#   SKIP_NGINX=1  → ne vérifie pas la configuration nginx servie (voir étape 6)
#   HEALTH_TIMEOUT=120  → délai max (s) d'attente du healthcheck backend
#
set -euo pipefail

# Se placer à la racine du dépôt (là où vit ce script et docker-compose.yml),
# quel que soit le répertoire d'appel.
cd "$(dirname "$(readlink -f "$0")")"

HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-120}"
# Services à (re)construire : arguments passés, sinon backend + frontend.
if [ "$#" -eq 0 ]; then
  SERVICES=(backend frontend)
else
  SERVICES=("$@")
fi

log()  { printf '\033[1;34m▶ %s\033[0m\n' "$*"; }
ok()   { printf '\033[1;32m✓ %s\033[0m\n' "$*"; }
err()  { printf '\033[1;31m✗ %s\033[0m\n' "$*" >&2; }

die() { err "$*"; exit 1; }

# ── Pré-requis ────────────────────────────────────────────────────────────────
command -v docker >/dev/null 2>&1 || die "docker introuvable."
docker compose version >/dev/null 2>&1 || die "'docker compose' (v2) introuvable."
[ -f docker-compose.yml ] || die "docker-compose.yml absent — mauvais répertoire ?"

# ── Garde-fou APP_ENV (AVANT de déployer) ─────────────────────────────────────
# Valeur effective : ligne explicite du .env, sinon défaut du compose (production).
effective_app_env() {
  local v=""
  if [ -f .env ]; then
    v="$(grep -E '^[[:space:]]*APP_ENV=' .env | tail -1 | cut -d= -f2- | tr -d '[:space:]')"
  fi
  printf '%s' "${v:-production}"
}

APP_ENV_FILE="$(effective_app_env)"
if [ "$APP_ENV_FILE" != "production" ] && [ "${ALLOW_DEV:-0}" != "1" ]; then
  die "APP_ENV=$APP_ENV_FILE dans .env — refus de déployer en production.
  Corrige .env (APP_ENV=production) ou force explicitement avec ALLOW_DEV=1."
fi
ok "Pré-vol : APP_ENV=$APP_ENV_FILE"

# ── 1) Pull ───────────────────────────────────────────────────────────────────
if [ "${SKIP_PULL:-0}" = "1" ]; then
  log "git pull sauté (SKIP_PULL=1)"
else
  branch="$(git rev-parse --abbrev-ref HEAD)"
  log "git pull --ff-only origin $branch"
  git pull --ff-only origin "$branch"
fi

# Commit déployé → exposé par GET / (champ "commit") pour le diagnostic.
export GIT_SHA="$(git rev-parse --short HEAD 2>/dev/null || echo '')"
ok "Commit déployé : ${GIT_SHA:-inconnu}"

# ── 2) Build ──────────────────────────────────────────────────────────────────
log "docker compose build ${SERVICES[*]}"
docker compose build "${SERVICES[@]}"

# ── 3) Recreate ───────────────────────────────────────────────────────────────
# Un `up` groupé s'arrête net (set -e) au premier service malade : lors de
# l'incident du 02/07, le script sortait sans afficher aucun log et laissait le
# frontend en « Created » (site down). On recrée donc chaque service
# individuellement en tolérant l'échec — le verdict (et le dump des logs du
# service malade) est rendu à l'étape 4 par wait_healthy.
for svc in "${SERVICES[@]}"; do
  log "docker compose up -d --no-deps $svc"
  docker compose up -d --no-deps "$svc" || err "$svc : le démarrage a échoué (verdict à l'étape santé)"
done

# ── 4) Attente healthcheck ────────────────────────────────────────────────────
wait_healthy() {
  local svc="$1" timeout="$2" waited=0 cid status has_health
  cid="$(docker compose ps -q "$svc" 2>/dev/null || true)"
  [ -n "$cid" ] || { err "$svc : conteneur introuvable"; return 1; }

  has_health="$(docker inspect -f '{{if .State.Health}}yes{{else}}no{{end}}' "$cid")"
  if [ "$has_health" = "no" ]; then
    # Pas de healthcheck (frontend, nginx…) : on vérifie juste qu'il tourne.
    if [ "$(docker inspect -f '{{.State.Running}}' "$cid")" = "true" ]; then
      ok "$svc : running (pas de healthcheck défini)"; return 0
    fi
    err "$svc : arrêté"; return 1
  fi

  while [ "$waited" -lt "$timeout" ]; do
    status="$(docker inspect -f '{{.State.Health.Status}}' "$cid")"
    case "$status" in
      healthy)   ok "$svc : healthy"; return 0 ;;
      unhealthy) err "$svc : unhealthy"; docker compose logs --tail=40 "$svc" || true; return 1 ;;
    esac
    sleep 3; waited=$((waited + 3))
  done
  err "$svc : timeout (${timeout}s) — dernier statut=$status"
  docker compose logs --tail=40 "$svc" || true
  return 1
}

log "Vérification de la santé des services…"
failed=()
for svc in "${SERVICES[@]}"; do
  wait_healthy "$svc" "$HEALTH_TIMEOUT" || failed+=("$svc")
done
if [ "${#failed[@]}" -gt 0 ]; then
  err "État complet des conteneurs :"
  docker compose ps -a || true
  die "Déploiement échoué : service(s) non sain(s) : ${failed[*]}"
fi

# ── 5) Garde-fou APP_ENV (APRÈS recréation, valeur réellement vue par le process)
if printf '%s\n' "${SERVICES[@]}" | grep -qx backend; then
  running_env="$(docker compose exec -T backend printenv APP_ENV 2>/dev/null | tr -d '[:space:]' || true)"
  if [ "$running_env" != "production" ] && [ "${ALLOW_DEV:-0}" != "1" ]; then
    die "Le backend tourne en APP_ENV='$running_env' (attendu: production).
  Vérifie le .env et relance, ou force avec ALLOW_DEV=1."
  fi
  ok "Backend en cours d'exécution : APP_ENV=$running_env"
fi

# ── 6) nginx : la configuration SERVIE doit être celle du dépôt ───────────────
# Mesuré le 30/08/2026, et invisible autrement : docker-compose.yml monte UN
# FICHIER (./nginx/nginx.conf:/etc/nginx/conf.d/default.conf:ro). Un bind mount
# de fichier unique est attaché à l'inode, pas au chemin — or `git pull` ne
# modifie pas un fichier en place : il écrit un temporaire et le renomme
# par-dessus. Le conteneur continue donc de lire l'ANCIEN fichier, qui survit à
# sa propre suppression tant que le montage existe.
#
# `nginx -s reload` n'y change rien : il recharge fidèlement ce que le conteneur
# voit, et répond « signal process started ». Ce jour-là, un durcissement de CSP
# est resté inappliqué sans qu'aucune commande ne le signale — le fichier était
# bon sur le disque, le rechargement disait avoir réussi, et la politique servie
# était l'ancienne. Seule la recréation du conteneur remonte le montage.
#
# On ne compare donc pas des commits, qui ne diraient rien de ce que le
# conteneur lit : on compare le fichier DANS le conteneur au fichier du dépôt.
# Ça attrape aussi une édition faite à la main et jamais appliquée, et le cas
# `SKIP_PULL=1`.
verifier_nginx() {
  local cid servie attendu i

  cid="$(docker compose ps -q nginx 2>/dev/null || true)"
  if [ -z "$cid" ]; then
    log "nginx : conteneur absent — démarrage"
    docker compose up -d --no-deps nginx || { err "nginx : démarrage impossible"; return 1; }
    return 0
  fi

  attendu="$(cat nginx/nginx.conf)"
  servie="$(docker compose exec -T nginx cat /etc/nginx/conf.d/default.conf 2>/dev/null || true)"
  [ -n "$servie" ] || { err "nginx : configuration illisible dans le conteneur"; return 1; }

  if [ "$servie" = "$attendu" ]; then
    ok "nginx : la configuration servie est celle du dépôt"
    return 0
  fi

  log "nginx : le conteneur lit une configuration différente du dépôt — recréation"

  # VALIDER AVANT DE TOUCHER au conteneur qui sert. Une configuration invalide
  # ferait tomber le site entier ; ici, l'échec laisse nginx intact et servant
  # l'ancienne configuration. `compose run` monte le fichier à neuf (donc la
  # bonne version) et rejoint le réseau du projet, comme le vrai conteneur.
  # (Les services sont désormais résolus à chaque requête, et non au
  # chargement : `nginx -t` ne dépend plus de leur présence.)
  local sortie_test
  if ! sortie_test="$(docker compose run --rm --no-deps nginx nginx -t 2>&1)"; then
    err "nginx : la configuration du dépôt est INVALIDE — conteneur laissé intact"
    printf '%s\n' "$sortie_test" | tail -20
    return 1
  fi

  docker compose up -d --force-recreate --no-deps nginx \
    || { err "nginx : recréation échouée"; return 1; }

  # Le conteneur vient de redémarrer : quelques essais avant de conclure.
  for i in 1 2 3 4 5; do
    servie="$(docker compose exec -T nginx cat /etc/nginx/conf.d/default.conf 2>/dev/null || true)"
    [ -n "$servie" ] && break
    sleep 2
  done

  if [ "$servie" != "$attendu" ]; then
    err "nginx : après recréation, la configuration servie diffère TOUJOURS du dépôt"
    return 1
  fi
  ok "nginx : configuration à jour (conteneur recréé)"
}

if [ "${SKIP_NGINX:-0}" = "1" ]; then
  log "Vérification nginx sautée (SKIP_NGINX=1)"
else
  verifier_nginx || die "Déploiement échoué : nginx ne sert pas la configuration du dépôt."
fi

ok "Déploiement terminé."
echo
echo "Vérifs rapides :"
echo "  docker compose exec -T backend python -c \"import urllib.request as u; print(u.urlopen('http://localhost:8000/').read().decode())\"  # {version, commit=${GIT_SHA:-null}}"
echo "  curl -s http://127.0.0.1:8088/api/metrics # état ops (connecteurs, fraîcheur)"

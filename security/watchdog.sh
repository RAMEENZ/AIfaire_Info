#!/usr/bin/env bash
#
# watchdog.sh — Relance un service du stack resté arrêté, et PRÉVIENT.
#
# Pourquoi : le 10/12/2026, le serveur s'est figé 3 à 4 minutes (03h47-03h51).
# Les healthchecks ont expiré sur tous les conteneurs à la fois, autoheal a
# voulu redémarrer frontend et backend, et le redémarrage du frontend a
# échoué. Il est resté ARRÊTÉ cinq heures, sans que rien ne le relance ni ne
# prévienne :
#   - `restart: unless-stopped` ignore un conteneur arrêté par l'API (autoheal) ;
#   - autoheal ne surveille que les conteneurs en marche.
# Ce script comble ce trou : il démarre ce qui devrait tourner et ne tourne
# pas, et envoie une alerte (WEBHOOK_URL) chaque fois qu'il a dû agir.
#
# Il ne reconstruit ni ne recrée jamais rien (--no-build --no-recreate) : il
# remet en marche le conteneur existant, ou crée celui qui manque à partir de
# l'image déjà construite. Un déploiement reste l'affaire de deploy.sh.
#
# Installation (crontab root, comme les sauvegardes — sudo crontab -e) :
#   */5 * * * *  WEBHOOK_URL=https://ntfy.sh/ton-topic /opt/aifaire/security/watchdog.sh >> /var/log/aifaire-watchdog.log 2>&1
#
# Arrêt VOLONTAIRE d'un service (maintenance) : créer le fichier
# `.watchdog-pause` à la racine du dépôt avant `docker compose stop …`, et le
# supprimer après. Sans lui, un service arrêté à la main est relancé au bout
# de MIN_ARRET_MINUTES. (`docker compose down` ne pose pas ce problème le
# temps de l'opération, mais le watchdog recréerait les services au passage
# suivant : même consigne.)
#
# Code de sortie : 0 = tout tourne (au besoin après relance) ou pause,
#                  1 = un service n'a pas pu être relancé, ou Docker ne répond pas.
#
set -uo pipefail

# Racine du dépôt (là où vivent docker-compose.yml et .env), quel que soit le
# répertoire d'appel — cron lance depuis $HOME.
cd "$(dirname "$(readlink -f "$0")")/.." || exit 1

WEBHOOK_URL="${WEBHOOK_URL:-}"
# Délai de grâce : un conteneur arrêté depuis moins longtemps est laissé
# tranquille — deploy.sh le recrée peut-être en ce moment même.
MIN_ARRET_MINUTES="${MIN_ARRET_MINUTES:-3}"
# Un échec qui dure ne doit pas envoyer une alerte toutes les 5 minutes.
RAPPEL_MINUTES="${RAPPEL_MINUTES:-60}"
ETAT_DIR="${ETAT_DIR:-/var/tmp/aifaire-watchdog}"

log() { printf '%s  %s\n' "$(date '+%F %T')" "$*"; }
notify() {
  [[ -n "${WEBHOOK_URL}" ]] || return 0
  # Le message reprend la sortie de Docker, qui peut contenir guillemets,
  # barres obliques inverses ou retours à la ligne : sans nettoyage, le JSON
  # serait invalide et Slack ou Discord refuseraient l'alerte.
  local msg="$1"
  msg="${msg//\\/\/}"; msg="${msg//\"/\'}"; msg="${msg//$'\n'/ }"; msg="${msg//$'\r'/ }"
  curl -fsS -m 15 -H 'Content-Type: application/json' \
       -d "{\"text\":\"[aifaire-watchdog] ${msg}\",\"content\":\"[aifaire-watchdog] ${msg}\"}" \
       "${WEBHOOK_URL}" >/dev/null 2>&1 || true
}
# Alerte d'échec limitée à une par RAPPEL_MINUTES et par sujet ($1).
alerte_echec() {
  local marque="${ETAT_DIR}/$1.echec" age
  if [[ -f "${marque}" ]]; then
    age=$(( ( $(date +%s) - $(stat -c %Y "${marque}") ) / 60 ))
    (( age >= RAPPEL_MINUTES )) || return 0
  fi
  notify "$2"
  touch "${marque}"
}
minutes_depuis() {  # date ISO 8601 (format Docker) → minutes écoulées
  local t
  t="$(date -d "$1" +%s 2>/dev/null)" || { echo 999999; return; }
  echo $(( ( $(date +%s) - t ) / 60 ))
}
etat_de() {  # service → état du conteneur (vide s'il n'existe pas)
  local cid
  cid="$(docker compose ps -a -q "$1" 2>/dev/null | head -n1)"
  [[ -n "${cid}" ]] || return 0
  docker inspect -f '{{.State.Status}}' "${cid}" 2>/dev/null
}

if [[ -f .watchdog-pause ]]; then
  log "pause (.watchdog-pause présent) — aucune action"
  exit 0
fi

mkdir -p "${ETAT_DIR}"
# Une seule exécution à la fois : une relance lente ne doit pas être doublée
# par le passage suivant.
exec 9>"${ETAT_DIR}/verrou"
flock -n 9 || { log "exécution précédente encore en cours — sortie"; exit 0; }

if ! services="$(docker compose config --services 2>&1)"; then
  log "ERREUR : docker compose ne répond pas : ${services}"
  alerte_echec docker "Docker ne répond pas sur le serveur : ${services:0:200}"
  exit 1
fi
rm -f "${ETAT_DIR}/docker.echec"

code=0
for svc in ${services}; do
  cid="$(docker compose ps -a -q "${svc}" 2>/dev/null | head -n1)"
  if [[ -z "${cid}" ]]; then
    etat="absent"
    depuis=999999
  else
    etat="" fin="" cree=""
    read -r etat fin cree < <(docker inspect -f '{{.State.Status}} {{.State.FinishedAt}} {{.Created}}' "${cid}" 2>/dev/null)
    etat="${etat:-inconnu}"
    case "${etat:-}" in
      # restarting : la politique `restart` de Docker est déjà à l'œuvre ;
      # paused : geste volontaire.
      running|restarting|paused) rm -f "${ETAT_DIR}/${svc}.echec"; continue ;;
    esac
    # Un conteneur jamais démarré n'a pas de FinishedAt : on part de sa création.
    if [[ "${etat}" == "created" ]]; then
      depuis="$(minutes_depuis "${cree}")"
    elif [[ -n "${fin}" ]]; then
      depuis="$(minutes_depuis "${fin}")"
    else
      depuis=999999
    fi
    if (( depuis < MIN_ARRET_MINUTES )); then
      log "${svc} : ${etat} depuis ${depuis} min — délai de grâce"
      continue
    fi
  fi

  log "${svc} : ${etat} — relance"
  sortie="$(docker compose up -d --no-deps --no-build --no-recreate "${svc}" 2>&1)"
  sleep 5
  if [[ "$(etat_de "${svc}")" == "running" ]]; then
    log "${svc} : relancé"
    notify "${svc} était ${etat} et a été relancé automatiquement. Cause à chercher : docker compose logs ${svc} ; journalctl -u docker."
    rm -f "${ETAT_DIR}/${svc}.echec"
  else
    code=1
    log "ERREUR : ${svc} ne redémarre pas : ${sortie}"
    alerte_echec "${svc}" "${svc} est ${etat} et NE REDÉMARRE PAS — site possiblement en panne. ${sortie:0:200}"
  fi
done

exit "${code}"

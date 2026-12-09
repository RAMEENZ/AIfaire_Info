import httpx
from datetime import datetime, timezone
from typing import Any

from app.connectors.base import BaseConnector, SourceUnavailable

# Migration 2026 : le portail open data SNCF (ressources.data.sncf.com,
# plateforme Opendatasoft) a renommé les datasets de perturbations. Les anciens
# slugs renvoient des 404. On garde plusieurs slugs plausibles pour couvrir les
# variantes courantes (disruptions / infotrafic temps réel).
#
# « regularite-mensuelle-tgv-aqst » a été retiré de cette liste : ce sont des
# statistiques MENSUELLES de ponctualité, pas des perturbations. Si le jeu
# précédent ne répondait pas, ses lignes devenaient des « Perturbation SNCF
# inconnue », toutes avec la même URL vide. Plus généralement, un jeu dont
# aucun enregistrement ne porte d'identifiant n'a pas le schéma attendu : on
# passe au suivant (cf. fetch).
_ENDPOINTS = [
    "https://ressources.data.sncf.com/api/explore/v2.1/catalog/datasets/incidents-securite/records?limit=100&order_by=date%20desc",
    "https://ressources.data.sncf.com/api/explore/v2.1/catalog/datasets/disruptions/records?limit=100&order_by=updated%20desc",
    "https://ressources.data.sncf.com/api/explore/v2.1/catalog/datasets/disruptions-sncf-voyageurs/records?limit=100&order_by=updated%20desc",
    "https://ressources.data.sncf.com/api/explore/v2.1/catalog/datasets/infotrafic-temps-reel/records?limit=100",
    "https://ressources.data.sncf.com/api/explore/v2.1/catalog/datasets/infotrafic/records?limit=100",
]

UA = "faire-info/1.0"


def _parse_iso(value: Any) -> str | None:
    """Date ISO 8601 → chaîne ISO en UTC ; sans fuseau, supposée en UTC.

    L'ancienne version tronquait à 19 caractères, donc jetait le décalage :
    « 10:00+01:00 » devenait 10:00 UTC, une heure trop tard.
    """
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _first_nonempty(record: dict, *keys: str) -> str:
    for k in keys:
        v = record.get(k)
        if v and str(v).strip():
            return str(v).strip()
    return ""


def _source_url(record: dict) -> str:
    """Lien de l'enregistrement, à défaut une URL bâtie sur son identifiant.

    Vide si l'enregistrement n'a ni l'un ni l'autre : il est alors écarté. Une
    URL vide partagée par plusieurs perturbations les fondait en une seule
    (source_url est la clé d'unicité des événements).
    """
    links = record.get("links")
    if isinstance(links, list) and links and isinstance(links[0], dict):
        href = str(links[0].get("href") or "").strip()
        if href:
            return href
    disruption_id = _first_nonempty(record, "disruption_id", "id")
    if disruption_id:
        return f"https://ressources.data.sncf.com/disruption/{disruption_id}"
    return ""


class SNCFConnector(BaseConnector):
    @property
    def name(self) -> str:
        return "sncf"

    @property
    def replace_on_ingest(self) -> bool:
        return True

    async def fetch(self) -> list[dict[str, Any]]:
        # follow_redirects=True : cohérence avec les portails Opendatasoft qui
        # peuvent renvoyer des 301 vers le domaine/dataset migré.
        async with httpx.AsyncClient(
            timeout=20.0, headers={"User-Agent": UA}, follow_redirects=True
        ) as client:
            for url in _ENDPOINTS:
                try:
                    resp = await client.get(url)
                except Exception as exc:
                    self._logger.warning("SNCF endpoint %s failed: %s", url, exc)
                    continue
                if resp.status_code != 200:
                    self._logger.warning("SNCF endpoint %s returned %d", url, resp.status_code)
                    continue
                try:
                    records = resp.json().get("results")
                except Exception as exc:
                    self._logger.warning("SNCF endpoint %s: réponse illisible (%s)", url, exc)
                    continue
                if not isinstance(records, list):
                    self._logger.warning("SNCF endpoint %s: pas de champ « results »", url)
                    continue
                if not records:
                    # Jeu joignable et vide : vrai retour au calme.
                    return []
                results = self._parse_records(records)
                if results:
                    return results
                # Des enregistrements, mais aucun avec un identifiant : ce
                # n'est pas un jeu de perturbations. Le suivant peut l'être.
                self._logger.warning(
                    "SNCF endpoint %s: schéma inattendu, aucun des %d enregistrements "
                    "n'a d'identifiant", url, len(records),
                )

        # Lever plutôt que renvoyer [] : en replace_on_ingest, le vide
        # effacerait les perturbations en cours (cf. base.SourceUnavailable).
        raise SourceUnavailable(
            f"aucun des {len(_ENDPOINTS)} jeux de données SNCF n'a fourni de perturbations exploitables"
        )

    def _parse_records(self, records: list[Any]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        now_iso = datetime.now(timezone.utc).isoformat()
        sans_identifiant = 0

        for record in records:
            try:
                if not isinstance(record, dict):
                    sans_identifiant += 1
                    continue
                source_url = _source_url(record)
                if not source_url:
                    sans_identifiant += 1
                    continue
                disruption_id = _first_nonempty(record, "disruption_id", "id")

                titre = _first_nonempty(record, "cause", "severity", "status", "disruption_id", "title")
                if not titre:
                    titre = f"Perturbation SNCF {disruption_id or 'inconnue'}"

                date_pub = _parse_iso(record.get("updated") or record.get("start_date")) or now_iso

                severity = (record.get("severity") or "").lower()
                gravite = 2 if "major" in severity else 1 if severity else 0

                lieu_nom = _first_nonempty(record, "stop_area_name", "network", "line_name")

                desc_parts = []
                for field in ("severity", "cause", "status", "effect", "message"):
                    val = record.get(field)
                    if val and str(val).strip():
                        desc_parts.append(f"{field}: {val}")
                description = " | ".join(desc_parts)

                results.append({
                    "source": self.name,
                    "source_url": source_url,
                    "titre": titre,
                    "auteur": "SNCF",
                    "date_publication": date_pub,
                    "date_evenement": None,
                    "categorie": "transport",
                    "gravite": gravite,
                    "lieu_nom": lieu_nom or None,
                    "lieu_code_insee": None,
                    "lieu_niveau": "national",
                    "description": description,
                    "skip_extraction": True,
                })
            except Exception as exc:
                self._logger.warning("Skipping SNCF record: %s", exc)
                continue

        if sans_identifiant and results:
            self._logger.info("SNCF : %d enregistrement(s) sans identifiant écarté(s)", sans_identifiant)
        return results

"""Peuple la base locale avec des données de test pour le développement.

Usage :
    python scripts/seed_dev_data.py            # 200 événements sur 7 jours
    python scripts/seed_dev_data.py --count 500 --days 30

Ne touche qu'à l'environnement de développement : refuse de tourner si
APP_ENV=production. Les événements sont générés aléatoirement (titre, source,
catégorie, gravité, lieu parmi une sélection de grandes villes) — parfait
pour tester l'interface sans attendre une vraie ingestion.
"""
import argparse
import asyncio
import os
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import AsyncSessionLocal  # noqa: E402
from app.models import Event  # noqa: E402

VILLES = [
    ("Paris", "75056", 48.8566, 2.3522),
    ("Lyon", "69123", 45.7640, 4.8357),
    ("Marseille", "13055", 43.2965, 5.3698),
    ("Toulouse", "31555", 43.6047, 1.4442),
    ("Nice", "06088", 43.7102, 7.2620),
    ("Nantes", "44109", 47.2184, -1.5536),
    ("Strasbourg", "67482", 48.5734, 7.7521),
    ("Bordeaux", "33063", 44.8378, -0.5792),
    ("Lille", "59350", 50.6292, 3.0573),
    ("Rennes", "35238", 48.1173, -1.6778),
    ("Grenoble", "38185", 45.1885, 5.7245),
    ("Dijon", "21231", 47.3220, 5.0415),
]

CATEGORIES = [
    "meteo", "crue", "seisme", "transport", "ordre_public", "incendie",
    "sante", "economie", "politique", "culture", "sport", "cyber", "pollution",
]

TITRES = [
    "Un fait marquant se produit à {ville}",
    "{ville} : les autorités annoncent une mesure",
    "Incident signalé près de {ville}",
    "{ville} : le trafic perturbé ce matin",
    "Alerte météo levée pour {ville}",
    "{ville} : une nouvelle infrastructure inaugurée",
    "Événement sportif à {ville} ce week-end",
    "{ville} : vigilance recommandée",
]

SOURCES = ["presse_rss", "meteo_france", "vigicrues", "sncf", "cert_fr", "spf"]


async def seed(count: int, days: int) -> None:
    if settings.APP_ENV == "production":
        print("ERREUR: APP_ENV=production — ce script est réservé au développement.")
        sys.exit(1)

    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        existing = await db.execute(select(Event))
        if existing.scalars().first() is not None:
            print("La base contient déjà des événements — rien à faire (purge d'abord si besoin).")
            return

        events: list[Event] = []
        for _ in range(count):
            ville, insee, lat, lon = random.choice(VILLES)
            cat = random.choice(CATEGORIES)
            gravite = random.choices([0, 1, 2, 3], weights=[50, 25, 15, 10])[0]
            titre = random.choice(TITRES).format(ville=ville)
            pub = now - timedelta(
                days=random.uniform(0, days),
                hours=random.uniform(0, 24),
            )
            ev = Event(
                id=str(uuid.uuid4()),
                source=random.choice(SOURCES),
                source_url=f"https://example.fr/article/{uuid.uuid4()}",
                titre=titre,
                auteur="Rédaction test",
                date_publication=pub,
                categorie=cat,
                gravite=gravite,
                lieu_nom=ville,
                lieu_code_insee=insee,
                lieu_lat=lat + random.uniform(-0.05, 0.05),
                lieu_lon=lon + random.uniform(-0.05, 0.05),
                lieu_niveau="commune",
                lieu_confiance_geo=0.9,
                resume_ia=f"Résumé de test pour « {titre} ».",
                tags=[cat, ville.lower()],
                score_confiance=0.8,
                created_at=pub,
            )
            events.append(ev)

        db.add_all(events)
        await db.commit()
        print(f"✓ {len(events)} événements de test insérés sur {days} jours.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed de données de test pour le dev local")
    parser.add_argument("--count", type=int, default=200, help="Nombre d'événements (défaut: 200)")
    parser.add_argument("--days", type=int, default=7, help="Étendue en jours (défaut: 7)")
    args = parser.parse_args()
    asyncio.run(seed(args.count, args.days))


if __name__ == "__main__":
    main()

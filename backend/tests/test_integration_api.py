"""Tests d'intégration des routes sur un vrai PostgreSQL/PostGIS.

Le reste de la suite tourne hors-ligne, sans base : rapide, mais incapable de
vérifier le SQL réellement émis (pagination, filtres spatiaux, upserts). Ces
tests comblent ce trou.

Ils ne s'exécutent que si `TEST_DATABASE_URL` est défini — la CI fournit un
service PostGIS ; en local, rien n'est requis et ils sont ignorés :

    TEST_DATABASE_URL=postgresql+asyncpg://postgres@/faire_test?host=/tmp&port=5433 pytest tests/test_integration_api.py
"""
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="TEST_DATABASE_URL non défini : tests d'intégration ignorés"
)


@pytest.fixture
async def client():
    """Application branchée sur la base de test, schéma recréé à neuf."""
    from app.database import Base, get_db
    import app.models  # noqa: F401 — enregistre les tables
    from app.main import app

    engine = create_async_engine(TEST_DATABASE_URL, future=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        ac.session_factory = session_factory  # type: ignore[attr-defined]
        yield ac
    app.dependency_overrides.clear()
    await engine.dispose()


async def _insert_events(session_factory, count: int, **overrides):
    """Insère `count` événements localisés à Lyon, du plus récent au plus ancien."""
    from app.models import Event

    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        for i in range(count):
            session.add(
                Event(
                    id=str(uuid.uuid4()),
                    source=overrides.get("source", "presse_rss"),
                    source_url=f"https://example.com/a{i}-{uuid.uuid4()}",
                    titre=overrides.get("titre", f"Événement {i}"),
                    auteur="Source",
                    date_publication=now - timedelta(minutes=i),
                    categorie=overrides.get("categorie", "actualite"),
                    gravite=overrides.get("gravite", 0),
                    lieu_nom=overrides.get("lieu_nom", "Lyon"),
                    lieu_code_insee=overrides.get("insee", "69123"),
                    lieu_lat=45.75,
                    lieu_lon=4.85,
                    lieu_niveau=overrides.get("niveau", "commune"),
                    lieu_confiance_geo=0.9,
                    geom="SRID=4326;POINT(4.85 45.75)",
                    resume_ia=overrides.get("resume", "Résumé " * 80),
                    tags=overrides.get("tags", []),
                    score_confiance=1.0,
                    created_at=now - timedelta(minutes=i),
                )
            )
        await session.commit()


async def test_pagination_offset_et_has_more(client):
    await _insert_events(client.session_factory, 25)

    r1 = await client.get("/api/events?limit=10&offset=0")
    assert r1.status_code == 200
    p1 = r1.json()
    assert len(p1["events"]) == 10
    assert p1["total"] == 25
    assert p1["offset"] == 0
    assert p1["has_more"] is True

    r2 = await client.get("/api/events?limit=10&offset=20")
    p2 = r2.json()
    assert len(p2["events"]) == 5
    assert p2["has_more"] is False

    # Aucun recouvrement entre les pages.
    ids1 = {e["id"] for e in p1["events"]}
    ids2 = {e["id"] for e in p2["events"]}
    assert ids1.isdisjoint(ids2)


async def test_resume_tronque_par_defaut_et_complet_sur_demande(client):
    await _insert_events(client.session_factory, 1)

    court = (await client.get("/api/events")).json()["events"][0]["resume_ia"]
    complet = (await client.get("/api/events?full=true")).json()["events"][0]["resume_ia"]

    assert court.endswith("…")
    assert len(court) < len(complet)
    # La fiche détaillée sert toujours le texte intégral.
    event_id = (await client.get("/api/events")).json()["events"][0]["id"]
    detail = (await client.get(f"/api/events/{event_id}")).json()
    assert detail["resume_ia"] == complet


async def test_recherche_textuelle(client):
    await _insert_events(client.session_factory, 3, titre="Incendie dans le Gard")
    await _insert_events(client.session_factory, 2, titre="Conseil municipal")

    r = await client.get("/api/events?q=incendie")
    data = r.json()
    assert data["total"] == 3
    assert all("Incendie" in e["titre"] for e in data["events"])


async def test_endpoint_carte_ne_renvoie_que_les_localises(client):
    from app.models import Event

    await _insert_events(client.session_factory, 4)
    # Un événement national, sans coordonnées : il ne doit pas apparaître.
    async with client.session_factory() as session:
        session.add(
            Event(
                id=str(uuid.uuid4()), source="presse_rss",
                source_url=f"https://example.com/national-{uuid.uuid4()}",
                titre="Événement national", date_publication=datetime.now(timezone.utc),
                categorie="actualite", gravite=0, lieu_niveau="national",
                lieu_confiance_geo=0.0, tags=[], score_confiance=1.0,
                created_at=datetime.now(timezone.utc),
            )
        )
        await session.commit()

    data = (await client.get("/api/events/map")).json()
    assert data["total"] == 4
    assert all(e["lieu_lat"] is not None for e in data["events"])
    # Charge utile allégée : pas de résumé.
    assert "resume_ia" not in data["events"][0]


async def test_filtre_bbox_spatial(client):
    await _insert_events(client.session_factory, 3)  # Lyon (4.85, 45.75)

    dedans = await client.get("/api/events?bbox=45.0,4.0,46.0,5.0")
    assert dedans.json()["total"] == 3

    dehors = await client.get("/api/events?bbox=48.0,2.0,49.0,3.0")  # Paris
    assert dehors.json()["total"] == 0


async def test_brief_local_par_departement(client):
    await _insert_events(client.session_factory, 3, insee="69123", gravite=2)
    await _insert_events(client.session_factory, 2, insee="75056")

    data = (await client.get("/api/brief/local?dept=69")).json()
    assert data["dept"] == "69"
    assert data["total"] == 3
    assert len(data["faits"]) == 3

    assert (await client.get("/api/brief/local?dept=ZZ")).status_code == 422


async def test_metrics_et_healthz(client):
    await _insert_events(client.session_factory, 5)

    metrics = (await client.get("/api/metrics")).json()
    assert metrics["total_events"] == 5
    assert metrics["localized_last_24h"] == 5
    assert metrics["localized_pct_24h"] == 100

    # /healthz doit répondre (503 attendu ici : aucun scheduler démarré).
    r = await client.get("/healthz")
    assert r.status_code in (200, 503)
    assert "reasons" in r.json()


async def test_abonnement_push_upsert(client, monkeypatch):
    """Un réabonnement met à jour la ligne existante au lieu d'en créer une
    seconde — sinon un changement de département dupliquerait les envois."""
    from app.api.routes import push as push_routes
    from app.models import PushSubscription
    from sqlalchemy import select

    monkeypatch.setattr(push_routes.settings, "VAPID_PUBLIC_KEY", "pub")
    monkeypatch.setattr(push_routes.settings, "VAPID_PRIVATE_KEY", "priv")

    body = {
        "endpoint": "https://push.example.com/abc",
        "keys": {"p256dh": "k", "auth": "a"},
        "departement": "69",
        "gravite_min": 3,
    }
    assert (await client.post("/api/push/subscribe", json=body)).status_code == 200
    body["departement"] = "75"
    assert (await client.post("/api/push/subscribe", json=body)).status_code == 200

    async with client.session_factory() as session:
        rows = (await session.execute(select(PushSubscription))).scalars().all()
    assert len(rows) == 1
    assert rows[0].departement == "75"


async def test_events_stats_history_vide_sans_agregat(client):
    r = await client.get("/api/stats/history?days=30")
    assert r.status_code == 200
    assert r.json()["stats"] == []


async def test_clean_extractions_repare_tags_et_resumes(client, monkeypatch):
    """La commande de réparation agit sur des données réelles : on la vérifie
    sur une vraie base, pas sur des objets simulés.

    Deux défauts corrigés dans le pipeline avaient déjà écrit en base : tags
    redondants avec le lieu/la catégorie, et résumés tranchés au caractère près.
    """
    from app.maintenance import clean_extractions
    from app.models import Event
    from sqlalchemy import select

    now = datetime.now(timezone.utc)
    resume_coupe = (
        "Le département peine à recruter des maîtres-nageurs sauveteurs pour "
        "surveiller les bassins cet été. La pénurie nationale att"
    )
    async with client.session_factory() as session:
        session.add(Event(
            id="repair-1", source="presse_rss",
            source_url=f"https://example.com/r-{uuid.uuid4()}",
            titre="Recrutement sous tension", date_publication=now,
            categorie="economie", gravite=0,
            lieu_nom="Leyme", lieu_niveau="commune", lieu_confiance_geo=0.9,
            tags=["leyme", "economie", "recrutement", "recrutement", "piscine"],
            resume_ia=resume_coupe, score_confiance=1.0, created_at=now,
        ))
        await session.commit()

    # `clean_extractions` ouvre sa propre session : on la branche sur la base
    # de test, sinon elle viserait la base de production.
    import app.maintenance as maintenance
    monkeypatch.setattr(maintenance, "AsyncSessionLocal", client.session_factory)

    simulation = await clean_extractions(dry_run=True)
    assert simulation["tags_nettoyes"] == 1
    assert simulation["resumes_repares"] == 1
    async with client.session_factory() as session:
        intact = (await session.execute(select(Event).where(Event.id == "repair-1"))).scalar_one()
        assert intact.resume_ia == resume_coupe, "le mode simulation ne doit rien écrire"

    await clean_extractions(dry_run=False)

    async with client.session_factory() as session:
        repare = (await session.execute(select(Event).where(Event.id == "repair-1"))).scalar_one()
    # Le lieu, la catégorie et le doublon sont partis ; le reste est conservé.
    assert repare.tags == ["recrutement", "piscine"]
    # Le résumé s'arrête à sa dernière phrase complète, sans moignon.
    assert repare.resume_ia.endswith("cet été.")
    assert "att" not in repare.resume_ia[-10:]


async def test_clean_extractions_laisse_intact_ce_qui_est_sain(client, monkeypatch):
    """Une passe de réparation qui abîme les données saines est pire que le
    défaut qu'elle corrige : elle doit être idempotente et sans effet ici."""
    from app.maintenance import clean_extractions
    from app.models import Event
    from sqlalchemy import select

    now = datetime.now(timezone.utc)
    async with client.session_factory() as session:
        session.add(Event(
            id="sain-1", source="presse_rss",
            source_url=f"https://example.com/s-{uuid.uuid4()}",
            titre="Incendie maîtrisé", date_publication=now,
            categorie="incendie", gravite=1,
            lieu_nom="Colmar", lieu_niveau="commune", lieu_confiance_geo=0.9,
            tags=["entrepôt", "pompiers"],
            resume_ia="Un entrepôt a brûlé cette nuit, sans faire de blessé.",
            score_confiance=1.0, created_at=now,
        ))
        await session.commit()

    import app.maintenance as maintenance
    monkeypatch.setattr(maintenance, "AsyncSessionLocal", client.session_factory)

    bilan = await clean_extractions(dry_run=False)
    assert bilan == {"tags_nettoyes": 0, "resumes_repares": 0,
                     "resumes_irreparables": 0, "points_ajoutes": 0,
                     "dry_run": False}

    async with client.session_factory() as session:
        e = (await session.execute(select(Event).where(Event.id == "sain-1"))).scalar_one()
    assert e.tags == ["entrepôt", "pompiers"]
    assert e.resume_ia == "Un entrepôt a brûlé cette nuit, sans faire de blessé."


async def test_clean_extractions_distingue_troncature_et_point_manquant(client, monkeypatch):
    """Deux causes d'absence de ponctuation finale, deux traitements.

    Le premier relevé en production comptait 125 résumés « irréparables » : la
    plupart n'étaient pas tranchés du tout, il leur manquait seulement le point.
    Les tronquer aurait détruit de l'information pour corriger une virgule.
    """
    from app.maintenance import clean_extractions
    from app.models import Event
    from sqlalchemy import select

    now = datetime.now(timezone.utc)
    # a) Tranché par l'ancienne coupe à 500 caractères.
    phrase = "Un incendie a détruit un entrepôt et mobilisé quarante pompiers. "
    tranche = (phrase * 9)[:500]
    # b) Résumé entier, sans point final.
    entier = "Trois blessés dans une collision à Colmar"

    async with client.session_factory() as session:
        for eid, resume in (("coupe-1", tranche), ("point-1", entier)):
            session.add(Event(
                id=eid, source="presse_rss",
                source_url=f"https://example.com/{eid}-{uuid.uuid4()}",
                titre=eid, date_publication=now, categorie="incendie", gravite=1,
                lieu_nom="Colmar", lieu_niveau="commune", lieu_confiance_geo=0.9,
                tags=[], resume_ia=resume, score_confiance=1.0, created_at=now,
            ))
        await session.commit()

    import app.maintenance as maintenance
    monkeypatch.setattr(maintenance, "AsyncSessionLocal", client.session_factory)

    bilan = await clean_extractions(dry_run=False)
    assert bilan["resumes_repares"] == 1
    assert bilan["points_ajoutes"] == 1

    async with client.session_factory() as session:
        rows = {
            e.id: e.resume_ia for e in
            (await session.execute(select(Event))).scalars().all()
        }
    # Le tronqué perd sa phrase incomplète…
    assert rows["coupe-1"].endswith("pompiers.")
    assert len(rows["coupe-1"]) < 500
    # …l'entier ne perd rien, il gagne son point.
    assert rows["point-1"] == "Trois blessés dans une collision à Colmar."


async def test_build_brief_prompts_repartition(client, monkeypatch):
    """La matière du brief se répartit bien en trois volets disjoints.

    C'est la mécanique la moins évidente du brief : « En régions » ne reçoit
    QUE ce qui n'a été retenu ni en alertes ni dans les 25 premières
    actualités. Un événement localisé mais récent part en « Actualité
    générale », pas en régions — ce test fige ce partage, qu'aucun autre
    n'observait.
    """
    from app.models import Event
    from app.pipeline.brief import SECTION_TITLES, build_brief_prompts

    now = datetime.now(timezone.utc)
    async with client.session_factory() as session:
        for i in range(32):
            session.add(Event(
                id=f"brief-{i}", source="presse_rss",
                source_url=f"https://example.com/brief-{i}-{uuid.uuid4()}",
                titre=f"Fait numéro {i}",
                date_publication=now - timedelta(minutes=i),
                categorie="incendie",
                # Les deux premiers sont des alertes (gravité ≥ 2).
                gravite=2 if i < 2 else 0,
                # Un lieu distinct par événement : sans cela la déduplication
                # par lieu viderait le volet régional.
                lieu_nom=f"Commune {i}", lieu_niveau="commune",
                lieu_confiance_geo=0.9, tags=[],
                resume_ia=f"Résumé du fait numéro {i}.",
                score_confiance=1.0, created_at=now,
            ))
        await session.commit()

    import app.pipeline.brief as brief_mod
    monkeypatch.setattr(brief_mod, "AsyncSessionLocal", client.session_factory)

    built = await build_brief_prompts(hours=24)
    assert built is not None
    _system, user_prompt, repartition = built

    # Les clés sont celles des sections : la répartition se lit en regard de
    # l'audit du texte produit.
    assert tuple(repartition) == SECTION_TITLES
    assert repartition["Alertes & vigilances"] == 2
    assert repartition["Actualité générale"] == 25  # plafond du volet
    assert repartition["En régions"] == 5  # le reliquat, ni alerte ni actualité
    assert sum(repartition.values()) == 32

    # Le reliquat, ce sont les plus anciens : ils doivent figurer dans le prompt.
    assert "Commune 31" in user_prompt


async def test_build_brief_prompts_sans_matiere(client, monkeypatch):
    """Fenêtre vide : None, et non un prompt sans faits à résumer."""
    from app.pipeline.brief import build_brief_prompts

    import app.pipeline.brief as brief_mod
    monkeypatch.setattr(brief_mod, "AsyncSessionLocal", client.session_factory)

    assert await build_brief_prompts(hours=24) is None


async def test_regions_priorise_la_gravite_sur_la_recence(client, monkeypatch):
    """« En régions » hiérarchise comme « Actualité générale », pas par récence.

    Portée exacte du tri : un événement de gravité 1 part d'ordinaire en
    actualité générale, qui trie déjà par gravité. Le volet régional puise en
    revanche dans une requête distincte, plus large (80 lignes contre 60) : les
    localisés au-delà des 60 plus récents ne sont jamais passés par ce tri.
    C'est ce vivier-là que la récence seule desservait — l'anecdote récente y
    précédait le fait notable plus ancien.
    """
    from app.models import Event
    from app.pipeline.brief import build_brief_prompts

    now = datetime.now(timezone.utc)
    async with client.session_factory() as session:
        for i in range(70):
            session.add(Event(
                id=f"reg-{i}", source="presse_rss",
                source_url=f"https://example.com/reg-{i}-{uuid.uuid4()}",
                titre=f"Fait {i}",
                date_publication=now - timedelta(minutes=i),
                categorie="incendie",
                # Le seul fait notable est aussi le PLUS ANCIEN : hors des 60
                # plus récents, donc invisible au tri de l'actualité générale.
                gravite=1 if i == 69 else 0,
                lieu_nom=f"Commune {i}", lieu_niveau="commune",
                lieu_confiance_geo=0.9, tags=[],
                resume_ia=f"Résumé {i}.", score_confiance=1.0, created_at=now,
            ))
        await session.commit()

    import app.pipeline.brief as brief_mod
    monkeypatch.setattr(brief_mod, "AsyncSessionLocal", client.session_factory)

    _system, user_prompt, repartition = await build_brief_prompts(hours=24)

    assert repartition["En régions"] == 8
    # Trié par la seule récence, « Commune 69 » tombait hors des huit retenues.
    volet = user_prompt.split("EN RÉGIONS")[-1] if "EN RÉGIONS" in user_prompt else user_prompt
    assert "Commune 69" in volet


async def test_test_extraction_n_interroge_pas_le_modele_hors_france(client, monkeypatch):
    """Les métriques doivent décrire la production, pas une extraction fictive.

    Le pipeline n'appelle pas le modèle sur un article jugé étranger. La
    commande de diagnostic, elle, l'appelait quand même pour l'affichage :
    l'article sur Bachar al-Assad montrait quatre tags et un résumé enrichi
    juste SOUS l'avertissement disant que le modèle n'est pas appelé (relevé
    du 11/08/2026). Tags, résumés et catégories étaient donc mesurés sur une
    sortie que la production ne produit jamais.
    """
    from app.models import Event
    import app.maintenance as maintenance
    import app.pipeline.extractor as extracteur

    now = datetime.now(timezone.utc)
    async with client.session_factory() as session:
        session.add(Event(
            id="etranger-1", source="presse_rss",
            source_url=f"https://exemple.fr/monde-{uuid.uuid4()}",
            titre="Le président syrien déchu, exilé en Russie, condamné à mort",
            date_publication=now, categorie="actualite", gravite=0,
            lieu_nom="national", lieu_niveau="national", lieu_confiance_geo=0,
            tags=[], resume_ia="Un tribunal syrien a rendu son verdict.",
            score_confiance=1.0, created_at=now,
        ))
        await session.commit()

    monkeypatch.setattr(maintenance, "AsyncSessionLocal", client.session_factory)
    monkeypatch.setattr(extracteur.settings, "MISTRAL_API_KEY", "clé-de-test")

    appels: list[str] = []

    async def modele_interdit(titre, description=None, full_text=None):
        appels.append(titre)
        raise AssertionError("le modèle ne doit pas être interrogé sur un article étranger")

    monkeypatch.setattr(extracteur, "extract_article", modele_interdit)

    await maintenance.test_extraction(limit=1)
    assert appels == []


async def test_health_expose_le_rythme_de_collecte(client, monkeypatch):
    """`/api/health` publie les heures de collecte pour que l'interface les
    affiche sans les recopier.

    L'interface affichait « Prochaine MàJ dans 2 h » sans jamais dire à quel
    rythme. Le propriétaire du site a dû poser la question. Coder « 7h, 12h,
    19h » en dur côté frontend l'aurait fait diverger d'INGEST_HOURS à la
    première modification, en silence — d'où la publication par l'API.
    """
    from app.config import settings

    monkeypatch.setattr(settings, "INGEST_HOURS", "6,18")
    monkeypatch.setattr(settings, "HOURLY_ALERT_INGESTION", False)

    data = (await client.get("/api/health")).json()

    # Les heures suivent le réglage : c'est tout l'intérêt de les servir.
    assert data["ingest_hours"] == [6, 18]
    assert data["ingest_timezone"] == settings.SCHEDULER_TIMEZONE
    assert data["hourly_alerts"] is False


async def test_feed_accepte_les_parametres_du_bouton_abonnement(client):
    """Le lien « S'abonner » construit côté frontend doit être accepté tel quel.

    Le piège est la forme des catégories : FastAPI attend `categories` RÉPÉTÉ.
    Un unique « categories=a,b » serait lu comme une seule catégorie nommée
    « a,b » et rejeté en 422 — le bouton mènerait à une page d'erreur, sans
    que rien côté frontend ne le signale.
    """
    await _insert_events(client.session_factory, 3)

    r = await client.get(
        "/api/feed.rss"
        "?categories=meteo&categories=transport"
        "&gravite_min=2&depuis_heures=168&dept=29"
    )
    assert r.status_code == 200, r.text
    assert "application/atom+xml" in r.headers["content-type"]

    # Et la forme fautive doit bien être refusée : c'est ce qui justifie
    # l'assertion `not.toContain("%2C")` du test frontend.
    mauvais = await client.get("/api/feed.rss?categories=meteo,transport")
    assert mauvais.status_code == 422


async def test_metrics_signale_une_extraction_degradee(client):
    """`tagged_pct_24h` : le témoin qui aurait rendu la panne du 03/09 visible.

    L'extraction par règles renvoie TOUJOURS zéro tag
    (extractor._rule_based_extract) ; l'extraction LLM en pose presque toujours.
    Quand le quota Mistral s'est épuisé, le pipeline a basculé sur les regex
    pendant sept jours : le fil continuait de se remplir, les 14 connecteurs
    restaient « ok » et /healthz voyait des données fraîches. Aucun indicateur
    ne bougeait. Celui-ci serait tombé à 0 %.
    """
    await _insert_events(client.session_factory, 3, tags=["incendie", "gard"])
    await _insert_events(client.session_factory, 1)  # sans tag : repli par règles

    metrics = (await client.get("/api/metrics")).json()
    assert metrics["presse_last_24h"] == 4
    assert metrics["tagged_pct_24h"] == 75

    # Les sources structurées ne passent jamais par le modèle : les compter
    # diluerait le signal jusqu'à le rendre inutile.
    await _insert_events(client.session_factory, 20, source="meteo_france")
    metrics = (await client.get("/api/metrics")).json()
    assert metrics["presse_last_24h"] == 4, "seule la presse doit compter"
    assert metrics["tagged_pct_24h"] == 75


async def test_metrics_expose_l_age_du_brief(client):
    """Le brief n'a aucun repli : c'est le premier indicateur à se figer.

    Resté à 168 h pendant la panne, sans que rien ne le signale — le site
    servait indéfiniment le brief du 3 septembre.
    """
    from app.models import DailyBrief

    metrics = (await client.get("/api/metrics")).json()
    assert metrics["brief_age_hours"] is None, "aucun brief : pas d'âge à donner"

    now = datetime.now(timezone.utc)
    async with client.session_factory() as session:
        session.add(DailyBrief(
            date=now - timedelta(days=7),
            content="Brief figé",
            event_count=37,
            generated_at=now - timedelta(hours=168),
        ))
        await session.commit()

    metrics = (await client.get("/api/metrics")).json()
    assert 167 <= metrics["brief_age_hours"] <= 169
    assert metrics["llm_circuit"]["ouvert"] is False


async def test_webhook_de_panne_envoye_une_fois_par_panne(client, monkeypatch):
    """L'alerte part au franchissement du seuil, pas à chaque run au-delà.

    Avec `>=`, une source morte renvoyait l'alerte à chaque passage — 24 fois
    par jour depuis que le passage horaire couvre six connecteurs. Le retour à
    la normale envoie, lui, son propre message, une fois."""
    from app.config import settings
    from app.pipeline import ingestor

    envoyes: list[tuple[str, int]] = []

    async def _alerte(name, failures, error):
        envoyes.append(("panne", failures))

    async def _retablissement(name, previous):
        envoyes.append(("retabli", previous))

    monkeypatch.setattr(ingestor, "AsyncSessionLocal", client.session_factory)
    monkeypatch.setattr(ingestor, "_send_webhook_alert", _alerte)
    monkeypatch.setattr(ingestor, "_send_recovery_alert", _retablissement)
    monkeypatch.setattr(settings, "WEBHOOK_URL", "https://hooks.example/x")
    monkeypatch.setattr(settings, "WEBHOOK_THRESHOLD", 3)

    now = datetime.now(timezone.utc)
    for _ in range(6):
        await ingestor._upsert_connector_status("opensky", now, "OpenSky : limite de débit (429)", 0)
    await ingestor._upsert_connector_status("opensky", now, None, 2)
    # Laisse s'exécuter les tâches de fond lancées par _spawn.
    for task in list(ingestor._background_tasks):
        await task

    assert envoyes == [("panne", 3), ("retabli", 6)]


async def test_presse_ecarte_les_urls_deja_en_base(client, monkeypatch):
    """La requête réelle de _known_urls, sur PostGIS : seules les URLs
    présentes en base reviennent, y compris au-delà d'une tranche de 5000."""
    import app.database
    from app.connectors.presse_rss import PresseRSSConnector

    await _insert_events(client.session_factory, 3)
    async with client.session_factory() as session:
        from sqlalchemy import select
        from app.models import Event
        en_base = [r[0] for r in await session.execute(select(Event.source_url))]

    monkeypatch.setattr(app.database, "AsyncSessionLocal", client.session_factory)
    inconnues = [f"https://example.com/neuf-{i}" for i in range(6000)]
    connues = await PresseRSSConnector()._known_urls(inconnues + en_base)
    assert connues == set(en_base)


async def test_metrics_expose_le_bilan_de_selection_presse(client):
    r = await client.get("/api/metrics")
    assert r.status_code == 200
    # Clé présente même avant toute ingestion (None) : un moniteur peut s'y fier.
    assert "presse_last_selection" in r.json()


async def test_retour_au_calme_efface_les_alertes(client, monkeypatch):
    """Collecte réussie et vide (vigilance levée, plus d'avion en urgence) :
    les événements de la source disparaissent, ceux des autres restent.

    `_replace_source_events` sortait en tête sur une liste vide, sans rien
    supprimer : les alertes levées restaient affichées jusqu'à la purge par
    âge (36 h à 72 h)."""
    from sqlalchemy import func, select

    from app.connectors.base import BaseConnector
    from app.models import Event
    from app.pipeline import ingestor

    class _CielCalme(BaseConnector):
        @property
        def name(self):
            return "opensky"

        @property
        def replace_on_ingest(self):
            return True

        async def fetch(self):
            return []

    await _insert_events(client.session_factory, 3, source="opensky")
    await _insert_events(client.session_factory, 2, source="presse_rss")
    monkeypatch.setattr(ingestor, "AsyncSessionLocal", client.session_factory)

    name, saved, error, ids = await ingestor.ingest_connector(_CielCalme())
    assert (saved, error) == (0, None)

    async with client.session_factory() as session:
        restants = dict(
            (await session.execute(select(Event.source, func.count()).group_by(Event.source))).all()
        )
    assert restants == {"presse_rss": 2}


async def test_un_evenement_regional_suit_sa_region(client):
    """Occitanie porte le code région « 76 » : elle concerne la Haute-Garonne
    (31), pas la Seine-Maritime (76). Le filtre par préfixe faisait l'inverse,
    dans le fil, le volet local du brief, le flux Atom et la carte des
    départements."""
    await _insert_events(client.session_factory, 1, insee="76540")             # Rouen
    await _insert_events(client.session_factory, 1, insee="31555")             # Toulouse
    await _insert_events(client.session_factory, 2, insee="76", niveau="region",
                         titre="Occitanie : budget régional")

    seine_maritime = (await client.get("/api/events?dept=76")).json()
    assert seine_maritime["total"] == 1
    haute_garonne = (await client.get("/api/events?dept=31")).json()
    assert haute_garonne["total"] == 3

    assert (await client.get("/api/brief/local?dept=76")).json()["total"] == 1
    assert (await client.get("/api/brief/local?dept=31")).json()["total"] == 3

    atom = (await client.get("/api/feed.rss?dept=76")).text
    assert atom.count("<entry>") == 1 and "Occitanie" not in atom

    geo = {d["code"]: d["event_count"]
           for d in (await client.get("/api/stats/geo")).json()["departments"]}
    assert geo == {"76": 1, "31": 1}


async def test_export_json_repond_et_filtre(client):
    """Déclarée après /events/{event_id}, la route lisait « export.json »
    comme un UUID et répondait 422 à chaque appel."""
    await _insert_events(client.session_factory, 3, categorie="meteo", gravite=2)
    await _insert_events(client.session_factory, 2, categorie="sport")

    r = await client.get("/api/events/export.json?categories=meteo")
    assert r.status_code == 200
    data = r.json()
    assert data["count"] == 3
    assert {e["categorie"] for e in data["events"]} == {"meteo"}


async def test_suggestions_de_lieux_et_jokers_like(client):
    await _insert_events(client.session_factory, 3, lieu_nom="Lyon")
    await _insert_events(client.session_factory, 1, lieu_nom="Lys-lez-Lannoy")
    await _insert_events(client.session_factory, 2, lieu_nom="Lambersart")

    r = await client.get("/api/search/suggestions?q=ly")
    assert r.status_code == 200
    # Préfixe insensible à la casse, les lieux les plus fréquents d'abord.
    assert [s["label"] for s in r.json()["suggestions"]] == ["Lyon", "Lys-lez-Lannoy"]

    # « _ » et « % » sont cherchés tels quels : non échappés, « l_ » et « l% »
    # remontaient Lyon, Lys-lez-Lannoy et Lambersart.
    for q in ("l_", "l%25"):
        r = await client.get(f"/api/search/suggestions?q={q}")
        assert r.json()["suggestions"] == [], q

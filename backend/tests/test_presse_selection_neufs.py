"""Le plafond presse ne doit être dépensé que pour des articles NEUFS.

Un article déjà en base qui reprenait une place repassait par le
téléchargement et le modèle, puis l'insertion l'écartait (ON CONFLICT DO
NOTHING) : une place du budget LLM perdue, et un article neuf évincé à sa
place. `PresseRSSConnector.fetch` consulte désormais la base avant le plafond
et publie le bilan de sa sélection (`last_selection`, exposé par /api/metrics).
"""
from app.connectors import presse_rss as pr

_FEEDS = [
    {"name": "Flux A", "url": "https://a.example/rss", "region": None},
    {"name": "Flux B", "url": "https://b.example/rss", "region": None},
    {"name": "Flux C", "url": "https://c.example/rss", "region": None},
]

# Titres distincts et sans signal marchand : ni la déduplication par titre
# ni le filtre commercial ne doivent intervenir dans ce test.
_TITRES = [
    "Inondation à Quimper les secours mobilisés", "Grève des transports à Lyon ce matin",
    "Incendie dans un entrepôt de Roubaix", "Collision entre deux trains près de Metz",
    "Tempête attendue sur la côte bretonne", "Fermeture d'une usine à Montbéliard",
    "Pollution aux particules fines à Grenoble", "Accident sur l'autoroute près de Nîmes",
    "Séisme ressenti dans les Pyrénées", "Coupure d'eau géante à Toulon",
]


def _articles_par_flux() -> dict[str, list[dict]]:
    """Trois articles par flux, du plus récent au plus ancien."""
    out: dict[str, list[dict]] = {}
    n = 0
    for f, cfg in enumerate(_FEEDS):
        out[cfg["url"]] = [
            {
                "source": "presse_rss",
                "source_url": f"https://{'abc'[f]}.example/article-{k}",
                "titre": _TITRES[n + k],
                "description": "",
                "date_publication": f"2026-12-09T1{5 - k}:0{f}:00+00:00",
            }
            for k in range(3)
        ]
        n += 3
    return out


def _connecteur(monkeypatch, connues: set[str], plafond: int):
    articles = _articles_par_flux()

    async def faux_fetch_feed(client, cfg, cache, logger=None):
        return [dict(a) for a in articles[cfg["url"]]], False

    monkeypatch.setattr(pr, "RSS_FEEDS", _FEEDS)
    monkeypatch.setattr(pr, "_fetch_feed", faux_fetch_feed)
    monkeypatch.setattr(pr.settings, "MAX_PRESSE_ARTICLES", plafond)

    c = pr.PresseRSSConnector()

    async def urls_connues(urls):
        return connues & set(urls)

    c._known_urls = urls_connues  # type: ignore[method-assign]
    return c


async def test_les_articles_connus_ne_prennent_pas_de_place(monkeypatch):
    # Les têtes des trois flux sont déjà en base : sans le filtre, elles
    # occupaient les trois places.
    connues = {"https://a.example/article-0", "https://b.example/article-0",
               "https://c.example/article-0"}
    c = _connecteur(monkeypatch, connues, plafond=3)

    retenus = await c.fetch()

    urls = {it["source_url"] for it in retenus}
    assert not urls & connues
    # La place revient au 2e article de chaque flux : la diversité est intacte.
    assert urls == {"https://a.example/article-1", "https://b.example/article-1",
                    "https://c.example/article-1"}


async def test_le_bilan_de_selection_compte_les_neufs_laisses(monkeypatch):
    connues = {"https://a.example/article-0"}
    c = _connecteur(monkeypatch, connues, plafond=4)

    await c.fetch()

    assert c.last_selection is not None
    bilan = {k: v for k, v in c.last_selection.items() if k != "at"}
    assert bilan == {
        "after_dedup": 9, "already_known": 1, "new": 8,
        "selected": 4, "dropped_new": 4, "cap": 4,
        # Flux tous nationaux : faute d'articles régionaux, ils reprennent
        # toutes les places au-delà de leur part (0.25 par défaut).
        "selected_regional": 0, "selected_national": 4, "national_share_max": 0.25,
    }


async def test_une_base_illisible_ne_bloque_pas_la_collecte(monkeypatch):
    """Repli : si la base ne répond pas, _known_urls renvoie un ensemble vide
    et la sélection se fait comme avant le filtre, sans lever."""
    import app.database

    def session_en_panne():
        raise ConnectionRefusedError("base injoignable")

    monkeypatch.setattr(app.database, "AsyncSessionLocal", session_en_panne)
    c = pr.PresseRSSConnector()
    assert await c._known_urls(["https://a.example/article-0"]) == set()

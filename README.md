# (ai)Faire Info — Agrégateur d'information géolocalisé (France)

Vue cartographique unifiée de l'actualité publique française en quasi temps réel.

## Stack

- **Backend** : Python 3.15 + FastAPI + GeoAlchemy2 + APScheduler
- **Frontend** : Next.js 16 + Leaflet + Tailwind CSS 4
- **Mobile** : Capacitor 8 — APK Android embarquant l'export statique du front (`mobile/`)
- **BDD** : PostgreSQL 16 + PostGIS 3.4
- **IA** : Mistral AI (extraction lieu + catégorie + teaser + briefs) — Ollama en fallback local
- **Géocodage** : BAN (api-adresse.data.gouv.fr) pour les communes + tables locales pour départements (101 centroïdes statiques), régions et DOM-TOM

## Sources

Quatorze connecteurs (`backend/app/pipeline/ingestor.py`, liste `CONNECTORS`) :

| Connecteur | Source | Catégorie | Accès |
|---|---|---|---|
| `meteo_france` | Météo-France Vigilance | Météo, Crue | Open data (Opendatasoft) |
| `vigicrues` | Vigicrues | Crue | API publique GeoJSON |
| `renass` | USGS FDSNWS (métropole + outre-mer) | Séisme | API publique |
| `presse_rss` | 848 flux RSS (presse, officiel, thématique) | Toutes | RSS |
| `sncf` | SNCF, alertes trafic (jeu « Horaires SNCF », licence ODbL) | Transport | Open data, flux SIRI SX Lite (XML) via le Point d'Accès National |
| `bison_fute` | Bison Futé, événements du réseau routier national non concédé (Licence Ouverte 2.0) | Transport | Open data, flux DATEX II (XML) |
| `incendies` | ici (ex-France Bleu) Provence/Azur, Sud Ouest | Incendie | RSS filtré par mots-clés |
| `cert_fr` | CERT-FR (ANSSI) | Cyber | RSS |
| `irsn` | ASNR (ex-IRSN/ASN) | Nucléaire | RSS |
| `air_quality` | LCSQA et associations Atmo régionales | Pollution | RSS |
| `opensky` | OpenSky Network — squawks d'urgence 7500/7600/7700 | Transport | API publique |
| `bluesky` | BlueSky — recherches de signaux d'alerte francophones | Variable | API publique |
| `wikipedia_fr` | Wikinews FR | Variable | RSS |
| `spf` | Santé publique France | Santé | RSS |

_Enedis (coupures d'électricité) a été retiré en 07/2026 : le portail open data a migré et le dataset temps réel a disparu._

### Flux RSS inclus

**Presse nationale** — France Info, France 24, France Inter, RFI, Le Monde, Le Figaro, Libération, CNews, Euronews…

**Presse régionale** — Ouest-France, La Voix du Nord, Sud-Ouest, DNA, Le Progrès, La Dépêche, Nice-Matin, L'Est Républicain, L'Indépendant, Le Télégramme, Paris-Normandie, Le Berry Républicain, L'Yonne Républicaine, et des centaines de titres locaux via actu.fr (13 régions) et MaVille.

**Radio publique** — 43 stations France Bleu, 10 antennes La 1ère (DOM-TOM).

**Sources officielles** — Santé Publique France, ANSM, Service-Public.fr, Sénat, Vie Publique.

**Thématiques** (F1, Gaming, Tech, Streaming, YouTube, Automobile, Art & Design, IT, Hardware, Overclocking, Info Positive).

## Pipeline

```
[Sources] → [Connectors] → [Extractor IA / règles] → [Geocoder BAN] → [Dédup] → [PostgreSQL+PostGIS] → [API FastAPI] → [Next.js + Leaflet]
```

Briefs : **9h00, 14h00, 21h00** — chacun suit son ingestion de deux heures, de quoi laisser l'enrichissement se terminer (`BRIEF_HOURS`). Un brief est marqué hebdomadaire en base (`is_weekly`) au lieu d'être deviné par la présence du mot « semaine » dans son texte.

Ingestions automatiques : **7h00, 12h00, 19h00** (heure Paris) — réveil, mi-journée, fin de journée, calées sur le rythme de publication de la presse plutôt que sur un intervalle régulier. Les heures sont configurables (`INGEST_HOURS`, défaut `7,12,19`) ; le plus grand écart, de 19h à 7h, fait douze heures, bien en deçà du seuil de fraîcheur qui déclare le conteneur malade. S'y ajoute un **passage horaire léger** (à :30) des sources d'alerte temps réel — météo, crues, séismes, perturbations SNCF et Bison Futé, avions en urgence — sans coût LLM (`HOURLY_ALERT_INGESTION`), qui couvre donc aussi la nuit.  
Purge quotidienne : **3h00** — TTL variable par source : 36h météo/vigicrues, 72h presse, 30j séismes. Juste avant la purge, les comptes quotidiens (jour × catégorie × département) sont figés dans `daily_stats` (exposés par `GET /api/stats/history`) : les tendances longues survivent à la purge.

Pour déclencher manuellement : `POST /api/ingest/run` (clé `INGEST_API_KEY`). Le bouton "Ingérer" de la StatusBar est réservé au dev/local (l'endpoint étant protégé par clé en production) : il est masqué par défaut et s'active via `NEXT_PUBLIC_ENABLE_INGEST_BUTTON=true`.

### Robustesse & qualité

- **Requêtes HTTP conditionnelles** : les flux RSS utilisent ETag / Last-Modified (`If-None-Match` / `If-Modified-Since`). Un flux inchangé répond `304` : bande passante économisée et risque de `429` réduit.
- **Déduplication des dépêches** : empreinte de titre déterministe (mots significatifs, insensible accents/casse) — les reprises d'une même dépêche sont regroupées sous un `cluster_id`. L'interface n'affiche le fait qu'une fois avec « +N sources ».
- **Plafond presse** : `MAX_PRESSE_ARTICLES` (défaut **300**) — cap appliqué après dédup, **sur les seuls articles absents de la base** : un article déjà ingéré qui reprenait une place repassait par le modèle pour être écarté à l'insertion, et évinçait un article neuf. Ce plafond fixe la consommation du modèle (ce nombre × 3 ingestions/jour) et la couverture — un cycle collecte de l'ordre de 7 900 titres. Il avait été abaissé à 40 après la panne du 03/09/2026, attribuée à un quota épuisé ; le diagnostic du 20/09 (PR #92) a montré que le modèle était sorti du palier gratuit, et que le volume n'y était pour rien. Remonté à 120, puis porté à 300 le 09/12/2026 pour la couverture régionale (900 articles par jour au lieu de 360 ; au moins 5 min d'appels au modèle par passage, à une requête par seconde). Au plus un quart de ce plafond va aux 56 flux nationaux (`PRESSE_PART_NATIONALE`) : publiant en continu, ils passaient en tête du round-robin et pouvaient en prendre près de la moitié. `/api/metrics` expose `presse_last_selection` (neufs collectés, retenus, laissés de côté, origine régionale ou nationale des retenus) à côté de `tagged_pct_24h`.
- **Santé des connecteurs** : chaque run met à jour `last_success` et un compteur d'échecs consécutifs. Un raté isolé → « dégradé » (orange) ; panne chronique (≥ 3 runs) → « erreur » (rouge). Visible dans la StatusBar. Webhook configurable (`WEBHOOK_URL`) : **une** alerte au franchissement du seuil, une au rétablissement — et non une à chaque run, ce qui faisait 24 messages par jour pour une source d'alerte morte. Une source qui ne répond pas (429, 5xx, réseau) lève `SourceUnavailable` au lieu de renvoyer une liste vide : pour les connecteurs `replace_on_ingest`, le vide sans erreur vaut « retour au calme » et effaçait les événements en cours.
- **Géocodage départemental hors-ligne** : les centroïdes des 101 départements sont une table statique (`geo_data.DEPT_CENTROIDS`), pas un appel réseau. `geo.api.gouv.fr` ayant cessé de renvoyer le champ `centre`, les vigilances Météo-France (par département) retombaient toutes en « national » et n'apparaissaient pas sur la carte ; la table locale rend cette donnée constante déterministe et instantanée.
- **Healthcheck de fraîcheur** : `GET /healthz` répond `503` si le scheduler ne planifie plus d'ingestion (ou la déclenche avec plus d'1 h de retard), ou si aucun événement n'a été ingéré depuis 26 h (`HEALTHZ_*`, grâce de 30 min au démarrage). Le healthcheck Docker pointe dessus, et le service `autoheal` redémarre automatiquement un backend « unhealthy ». Leçon de la panne de 07/2026 : un scheduler mort dans un processus vivant restait invisible avec un healthcheck qui ne testait que « l'API répond ».
- **Healthcheck du frontend** : le conteneur Next n'en avait aucun. `docker compose ps` et `deploy.sh` ne pouvaient dire que « running » — c'est-à-dire « le processus ne s'est pas arrêté », une information pauvre : un serveur qui démarre puis échoue à servir resterait « running » indéfiniment, et `autoheal` n'aurait rien à redémarrer. La sonde demande maintenant au serveur de **répondre** (`GET /`, page prérendue, sans appel au backend). Le déploiement du 30/08/2026, qui remplaçait toute la chaîne de build — Tailwind 4, Next 16, Turbopack, Node 22 — s'était validé sur ce seul mot.
- **Alertes de fraîcheur** : contrôle horaire (`app/pipeline/freshness.py`) sur **deux** pannes distinctes, car il en existe deux formes. (1) *Plus rien n'est ingéré* depuis 26 h → le pipeline est mort. (2) *Le brief n'est plus régénéré* depuis `BRIEF_MAX_AGE_HOURS` (30 h) → le pipeline tourne, mais le modèle de langage ne répond plus. Le second manquait, et c'est celui qui s'est produit : modèle Mistral sorti du palier gratuit le 03/09/2026, brief figé dix-sept jours, sans qu'aucune alerte soit possible — les événements continuaient d'arriver, donc le contrôle (1) voyait des données parfaitement fraîches. Anti-spam par motif (une alerte / 12 h, réarmée dès le retour à la normale) : une panne d'ingestion ne doit pas masquer un brief figé.
- **Logs persistants** : en plus de stdout, le backend écrit dans `LOG_DIR` (monté sur `./logs`, rotation 5 × 10 Mo). Les logs Docker `json-file` meurent avec le conteneur — l'autopsie de la panne de 07/2026 a été impossible pour cette raison. **Alembic ne doit pas les décrocher** : `fileConfig()` désactive par défaut tous les loggers existants *et* remplace les handlers de la racine. Appelée sans condition dans `alembic/env.py`, à chaque démarrage, elle a rendu le backend entièrement muet du 30/08 au 10/09/2026 — fichier comme stdout. Quand Mistral est tombé le 03/09, aucune ligne n'a été écrite. L'appel est désormais réservé à l'invocation en ligne de commande (`config.attributes["connection"]` distingue les deux cas), et deux tests verrouillent la garde.
- **Collecte RSS discrète** : au plus 3 requêtes simultanées vers un même domaine, **et** un intervalle minimal entre deux (`FEED_HOST_MIN_INTERVAL_SECONDS`, défaut 0,3 s). La concurrence seule borne les requêtes simultanées, pas le débit : trois en parallèle qui se renouvellent aussitôt restent des dizaines d'appels en quelques secondes. Le dimensionnement est contraint par le plus gros hôte — actu.fr et ses 114 flux, soit 34 s à tenir dans les 120 s de `CONNECTOR_FETCH_TIMEOUT_SECONDS`.
- **robots.txt respecté avant le fetch d'article** (`RESPECT_ROBOTS_TXT`, défaut `true`) : le `robots.txt` de l'hôte est consulté avant tout téléchargement de contenu complet — jamais avant la lecture du flux RSS lui-même, que l'éditeur publie pour être lu. L'analyse suit la **RFC 9309** et non la convention de 1996 : un groupe court jusqu'à la prochaine ligne `User-agent`, une ligne vide ne le termine pas. `RobotFileParser` de la bibliothèque standard applique encore l'ancienne règle, ce qui faisait disparaître l'interdiction chez les éditeurs qui aèrent leur fichier — exactement les plus stricts (Le Télégramme). Un `5xx` est traité comme une interdiction totale. Sont vérifiés non seulement notre propre agent, mais la liste des agents d'IA courants (`MistralAI-User`, `ClaudeBot`, `GPTBot`, `CCBot`…) : plusieurs éditeurs, dont Mediapart, nomment ceux-là sans avoir jamais écrit le nôtre. Réponses mises en cache 6 h par hôte. **Coût mesuré sur un cycle complet de 64 événements : −7,6 % de longueur de résumé, −9,5 % de tags** — l'alarme des premiers relevés (−25 % sur 12 événements) était un effet d'échantillon.
- **En-têtes de navigateur** : un User-Agent Firefox envoyé seul, sans en-tête d'acceptation, est une signature de robot. `Accept-Encoding` est en revanche **laissé à httpx** : l'annoncer à la main (`br`) fait répondre les serveurs en Brotli, que le client ne sait pas décoder faute du paquet — le corps arrive en binaire sous un HTTP 200 et le flux paraît vide, sans qu'aucune erreur ne soit levée.
- **Rapport de santé des flux** : `GET /api/health/feeds` liste les flux RSS en échec (compteur, dernière erreur, mis de côté ou non) — le tri des flux morts devient une lecture de quelques minutes. Complémentaire du sondage complet `python -m app.maintenance check-feeds`.
- **Métrique de localisation** : `/api/metrics` expose `localized_pct_24h` (% d'événements géolocalisés sur 24 h) — une chute brutale signale une régression silencieuse du géocodeur ou de l'extraction LLM.
- **Métrique d'enrichissement** : `/api/metrics` expose aussi `tagged_pct_24h` (% d'articles de presse portant au moins un tag), `brief_age_hours` et `llm_circuit`. Le ratio de tags est le témoin fiable de l'extraction IA : le repli par règles renvoie **toujours** zéro tag, le modèle en pose presque toujours. Il serait resté à 0 % pendant toute la panne du 03/09, pendant que le fil se remplissait et que les 14 connecteurs restaient au vert.
- **Disjoncteur du modèle** : après `MISTRAL_CIRCUIT_THRESHOLD` échecs définitifs d'affilée, les appels sont suspendus `MISTRAL_CIRCUIT_COOLDOWN_SECONDS` puis retentés — même remède que le circuit-breaker des flux RSS morts. La reprise sur 429 suppose une fenêtre qui se rouvre ; un refus permanent, non. Un 429 dont un en-tête `x-ratelimit-limit-*` vaut **0** (modèle fermé à ce palier — la panne du 03/09/2026) n'est plus réessayé : le circuit s'ouvre au premier refus et `llm_circuit.raison` dans `/api/metrics` dit en clair « modèle … inaccessible à ce palier — changer MISTRAL_MODEL ». Sans disjoncteur, chaque ingestion a continué d'émettre ~105 articles × 4 tentatives vouées à l'échec, trois fois par jour pendant une semaine — de l'ordre de 10 000 appels perdus, et plusieurs minutes ajoutées à chaque run pour le résultat qu'un abandon immédiat aurait donné.
- **Charge utile bornée** : `/events` est paginé (`offset`, `has_more`) et tronque les résumés IA à 220 caractères (`?full=true` pour le texte intégral). La réponse par défaut est passée de 451 Ko à environ un tiers ; le fil charge 200 événements puis la suite à la demande.
- **Carte alimentée séparément** : `/events/map` renvoie les seuls événements localisés, sans résumé ni tags — la carte reste complète quelle que soit la page affichée par le fil. La bulle d'un marqueur complète la fiche via `GET /events/{id}` **à son ouverture** : le détail n'est payé que pour les marqueurs réellement consultés. Sans ce complément, cliquer un marqueur ne rendait que le titre (régression de 08/2026, invisible sur les vigilances météo dont le titre porte toute l'information).
- **Reconnaissance de commune dans les titres** : `communes_db.commune_from_text` couvre les 35 000 communes de la table locale (contre ~70 grandes villes auparavant), avec trois garde-fous contre les homonymes — population ≥ 3 000, nom propre (majuscule), liste noire de noms ambigus (« Bar », « Le Port »…). Un faux marqueur trompant plus qu'une absence de marqueur, la détection s'abstient au moindre doute. Pour un flux régional, l'homonyme de la région l'emporte (« Saint-Denis » du *Parisien : Seine-Saint-Denis* n'est plus à La Réunion), et le chapô est aussi fouillé — mais n'y est retenue qu'une commune de la région du flux. Le flux ne fournit jamais un lieu que l'article ne nomme pas.
- **Jeu d'évaluation hors-ligne** : `tests/test_extraction_eval.py` rejoue un corpus annoté (catégorisation, détection de commune) sans réseau ni LLM, avec des seuils de non-régression. Permet de retoucher mots-clés, prompt ou modèle sans régresser à l'aveugle.
- **Contenus marchands écartés** : les flux de presse mêlent à l'actualité des articles d'affiliation (« Ce ventilateur est 40 € moins cher »), sans lieu ni gravité. `pipeline/commercial.py` les filtre avant le budget LLM, en exigeant **deux signaux concordants** — le compromis est asymétrique, écarter un vrai article coûte une information, en laisser passer un ne coûte qu'une ligne. `FILTER_COMMERCIAL_CONTENT=false` désactive. `app.maintenance audit-commercial` compte la pollution par source, pour décider entre filtrer et retirer un flux.
- **Notification de rétablissement** : le webhook signalait la panne d'un connecteur, jamais sa résolution. Un second message part au retour à la normale.
- **Cache Redis invalidé à l'ingestion** : `/events` continuait de servir la réponse d'avant pendant `REDIS_EVENTS_TTL` (120 s), y compris sur un rafraîchissement manuel juste après un run.
- **Tâches de fond référencées** : la boucle asyncio ne garde qu'une référence *faible* sur les tâches — sans référence forte, le ramasse-miettes peut en interrompre une en pleine exécution. Les notifications push et les alertes webhook étaient perdues au hasard.
- **Remplacement atomique des sources temps réel** : pour les connecteurs `replace_on_ingest` (météo, crues), la suppression et la réinsertion tiennent dans **une transaction**. La séquence précédente laissait la carte sans vigilances entre les deux, et un arrêt au mauvais moment les perdait jusqu'au passage suivant.
- **Aiguillage vers le modèle** : `_looks_french` épargne un appel LLM aux dépêches internationales. Le doute profite au français — seul un marqueur étranger net **dans le titre**, sans aucun indice français, fait renoncer. L'heuristique inverse (exiger un indice français explicite parmi une vingtaine de métropoles) privait d'extraction IA l'information locale, celle qui parle de petites communes : « Corte : un incendie se déclare » n'atteignait jamais le modèle. Se tromper vers « français » coûte un appel ; se tromper vers « étranger » dégrade durablement un article.
- **Toponymes exigeant une majuscule** : de nombreux départements portent le nom d'un mot courant (Cher, Var, Aube, Lot, Nord, Somme, Manche). La comparaison en minuscules géolocalisait « vacances moins cher » dans le Cher — un faux marqueur, le pire des résultats. Un nom de lieu dans un titre est un nom propre.
- **Mode hors ligne** : service worker à priorité réseau (`frontend/public/sw.js`) — cache uniquement en repli, version épinglée et purgée à l'activation, HTML jamais servi depuis le cache tant que le réseau répond. Bandeau « Hors ligne » dans l'interface. Les contours départementaux (`departements.geojson`) en font partie depuis leur vendorisation (§ *Données cartographiques et attributions*) : cross-origin auparavant, ils étaient ignorés par le service worker et absents de la carte hors ligne, sans que rien ne le signale.
- **Sauvegardes chiffrées, vérifiées et restaurées** : trois scripts, à planifier ensemble (voir `security/README.md`) — `backup-postgres.sh` (dump vérifié *avant* publication, rétention, copie rclone optionnelle hors-site), `backup-verify.sh` (contrôle quotidien : fraîcheur, déchiffrement, contenu), `restore-drill.sh` (exercice trimestriel : restaure réellement la dernière sauvegarde dans un conteneur vierge et interroge la base obtenue). **Les trois n'alertent que si `WEBHOOK_URL` figure sur leur ligne de cron**, et leur `notify()` avale les erreurs de `curl` — un webhook injoignable ne doit pas faire échouer une sauvegarde réussie, mais cela rend un webhook cassé silencieux. Configuré n'est pas fonctionnel : la marche à suivre pour le vérifier est dans `security/README.md`.

### Notifications Web Push (optionnel)

Désactivées tant qu'aucune clé VAPID n'est configurée : les endpoints
répondent alors `enabled: false` et l'interface masque le bouton. Pour les
activer :

```bash
docker compose exec backend python -m app.maintenance vapid-keys
# → reporter VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY / VAPID_CONTACT_EMAIL
#   dans le .env du serveur, puis :
docker compose up -d backend
```

La table `push_subscriptions` est créée par la migration `0003`, appliquée au
démarrage : il n'y a pas d'étape supplémentaire.

Fonctionnement : après chaque ingestion, les événements **nouvellement
insérés** de gravité ≥ 2 déclenchent une notification vers les abonnés dont le
département et le seuil correspondent. Trois garde-fous : au plus 3
notifications par cycle (une vigilance nationale produit des dizaines
d'événements graves d'un coup), rien au-delà de 6 h d'ancienneté (pas de
réveil pour du rattrapage après panne), et regroupement par `cluster_id` (une
reprise de la même dépêche remplace la notification au lieu de s'empiler).
Les abonnements révoqués (404/410) sont purgés automatiquement.

Changer de paire de clés invalide tous les abonnements existants. La clé
privée ne doit jamais être commitée.

### Interface

- **Page Tendances** (`/tendances`) : historique quotidien tiré de `daily_stats` — événements par jour empilés par catégorie, cumuls par catégorie et top des départements, sur 30 j / 90 j / 1 an.
- **Département épinglé** : un clic sur un département (carte) filtre le fil (événements du département + nationaux) ; l'épingle 📌 le mémorise entre les visites.
- **Archive des briefs** : les briefs précédents (14 derniers) sont consultables depuis le panneau Brief (`GET /api/brief/history`).
- **Bulles de la carte** : titre cliquable vers l'article d'origine, catégorie, gravité, lieu, résumé IA et tags. Le résumé est chargé à l'ouverture de la bulle ; en cas d'échec réseau, la bulle reste lisible et propose de réessayer plutôt que d'afficher un vide.
- **Intégration embed** (`/embed`) : la carte en plein écran, intégrable dans n'importe quel site via une iframe — `https://<domaine>/embed?dept=75&categories=meteo,crue`. Le bouton « Embed » du header (ou le raccourci `e`) copie le lien directement.

### Données cartographiques et attributions

- **Fonds de carte** : tuiles OpenStreetMap, attribuées dans la carte.
- **Contours départementaux** : `frontend/public/departements.geojson`, servi par
  l'application. Copie conforme de
  [gregoiredavid/france-geojson](https://github.com/gregoiredavid/france-geojson)
  (`departements-version-simplifiee.geojson`), issu de l'IGN Admin Express COG
  (édition 2018), sous
  [Licence Ouverte / Etalab](https://www.etalab.gouv.fr/licence-ouverte-open-licence/).
  Le fichier était auparavant tiré de `raw.githubusercontent.com` à l'exécution,
  chez chaque visiteur, sur une branche `master` non épinglée : le calque
  dépendait d'un dépôt tiers, ne fonctionnait pas hors ligne, et imposait une
  origine tierce de plus dans la CSP. La provenance et la somme de contrôle sont
  documentées en tête de `frontend/src/components/FranceMap.tsx` ; pour le mettre
  à jour, retélécharger le fichier, remplacer la somme, et incrémenter
  `CACHE_VERSION` dans `frontend/public/sw.js`.

### Supervision externe (recommandé)

Tout ce qui tourne sur le serveur meurt avec lui : ajoutez un moniteur externe
gratuit (UptimeRobot, healthchecks.io…) qui interroge `https://<votre-domaine>/api/metrics`
toutes les 5 minutes et alerte si la réponse est en erreur — ou, mieux, si
`events_last_24h` tombe à 0 (healthchecks.io accepte un simple ping planifié
depuis le serveur : `curl -fsS https://hc-ping.com/<uuid>` en cron après chaque
ingestion réussie).

### Brief quotidien

Généré à **9h00, 14h00 et 21h00** (heure Paris, `BRIEF_HOURS`) par Mistral, en trois volets distincts : **Alertes & vigilances**, **Actualité générale** et **En régions** (faits ancrés dans différents territoires).

Les titres de section sont un contrat avec l'interface (`DailyBrief.tsx` les reconnaît par égalité exacte) : si le modèle en oublie un, le brief est régénéré une fois avec un rappel ciblé. Le prompt (`build_brief_system_prompt`) impose une hiérarchie (le fait le plus important d'abord), la reprise des chiffres présents dans les données, l'interdiction de citer deux fois le même fait dans deux sections, et une liste de formules creuses bannies. Les jours creux, il demande explicitement d'écrire court plutôt que de meubler.

### Mise au point des prompts

Les prompts (extraction d'articles et rédaction du brief) se jugent sur ce
qu'ils produisent. Deux commandes les essaient sur les données réelles **sans
rien écrire en base** :

```bash
docker compose exec backend python -m app.maintenance test-brief [--hours 24]
docker compose exec backend python -m app.maintenance test-extraction [--limit 15]
```

`test-brief` affiche le brief obtenu puis un audit automatique (`audit_brief`) :
sections manquantes, formules creuses, Markdown résiduel, redites entre
sections. `test-extraction` rejoue l'extraction sur les derniers articles et
mesure ce qui compte — part de « actualite » (le fourre-tout), `lieu_type`
renseigné, nombre de tags, résumés qui paraphrasent le titre, résumés coupés en
cours de phrase.

Elle rejoue le **pipeline complet**, pas seulement l'appel au modèle, et
rapporte deux taux de « national » : celui du modèle seul, et celui qui subsiste
après les replis (code INSEE ou postal de l'URL, commune du titre ou du chapô,
toponyme du titre, raccourci `lieu_type`). Seul le second dit ce qui reste hors carte — ne mesurer que le
modèle donnait un tableau nettement plus sombre que la réalité.

Une troisième commande répare les extractions **déjà en base**, sans appeler le
modèle : tags qui répètent le lieu ou la catégorie, et résumés sans ponctuation
finale. Elle distingue deux cas que la structure du texte sépare — un résumé
*tranché* garde une phrase entière suivie d'un moignon (on jette le moignon), un
résumé *mal ponctué* n'a qu'une seule phrase complète (on ajoute le point plutôt
que d'amputer) :

```bash
docker compose exec backend python -m app.maintenance clean-extractions --dry-run
docker compose exec backend python -m app.maintenance clean-extractions
```

Les textes sont désormais tronqués sur une frontière de phrase ou de mot
(`sanitize.truncate_clean`) : une coupe au caractère près laissait des moignons
du genre « La pénurie nationale att » dans le fil, puis dans le brief du soir.

Côté non-régression, `tests/test_brief_prompt.py` et
`tests/test_extractor_prompt.py` verrouillent hors ligne ce que les prompts
doivent contenir, et `tests/test_extraction_eval.py` mesure sur corpus annoté
le taux de repli sur « actualite ».

## Sécurité

Architecture : tout le trafic entre via Cloudflare Tunnel — aucun port web exposé directement.

- Ports Docker bindés sur `127.0.0.1` (pas d'accès direct IP:port depuis Internet)
- Doc API fermée par défaut (`ENABLE_DOCS=false`)
- Headers de sécurité nginx (`X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, HSTS)
- Résolution DNS Docker dynamique (`resolver 127.0.0.11` **et** `proxy_pass` par variable — le `resolver` seul ne sert à rien avec un nom écrit en dur) : un conteneur recréé à une autre IP est retrouvé seul, et nginx démarre même si un service manque

Voir [`security/README.md`](security/README.md) pour les scripts de durcissement, backups chiffrés et config Cloudflare WAF.

## Démarrage local

### Prérequis
- Docker + Docker Compose
- Python 3.15 — celle de l'image Docker et de la CI
- Node.js 26 (LTS) — idem ; les versions impaires de Node ne sont jamais LTS

### Base de données (PostgreSQL + PostGIS)

```bash
docker compose -f docker-compose.dev.yml up -d
```

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # puis éditer .env

# Créer les tables (le démarrage le fait aussi tout seul)
alembic upgrade head

# Lancer
uvicorn app.main:app --reload --port 8000
```

### Migrations de schéma (Alembic)

**Alembic est le seul maître du schéma.** Le backend applique les migrations à
son démarrage : le conteneur peut être recréé par autoheal à tout moment, il
doit rester autonome. Il n'y a rien à lancer à la main pour un déploiement
ordinaire.

```bash
cd backend
alembic upgrade head        # applique les migrations (crée tout sur une base neuve)
alembic revision -m "..."   # nouvelle migration (opérations op.* explicites)
alembic current             # niveau de la base
alembic history             # historique des révisions
```

En production, si l'on veut migrer sans redémarrer :
`docker compose exec backend alembic upgrade head`.

Deux règles tiennent l'ensemble :

1. **`0001_baseline` ne change plus jamais.** Elle décrit le schéma tel qu'il
   était quand Alembic a pris la main, en DDL explicite. Toute évolution passe
   par une nouvelle révision — jamais par une retouche de l'existante.
2. **Ce que déclare une migration doit correspondre à `models.py`.**
   `tests/test_schema_migrations.py` compare les deux sur une base réelle et
   échoue à la moindre dérive. C'est ce test qui a révélé que les révisions
   0002 et 0003 posaient des `server_default` absents des modèles : une base
   neuve n'avait déjà pas le même schéma que la production.

Une base antérieure à Alembic (schéma présent, pas de table `alembic_version`)
est **estampillée** à la baseline au premier démarrage, puis migrée. Les
révisions suivantes sont toutes gardées : sur une telle base, elles ne font
rien. La bascule est inerte — même schéma, mêmes données.

> **Historique.** Trois mécanismes ont longtemps coexisté : `create_all` au
> démarrage, du DDL manuel dans `migrate_db()`, et des révisions Alembic que
> rien n'exécutait. Une colonne ajoutée avait trois domiciles possibles, et
> celui que ce README recommandait n'était pas celui qui s'exécutait. Les deux
> premiers ont été supprimés ; ce qu'ils garantissaient — les colonnes ajoutées
> par `ALTER TABLE`, les index trigrammes de recherche — vit désormais dans la
> baseline et dans la révision 0005.

### Frontend

```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```

Interface disponible sur http://localhost:3000  
API + Swagger : http://localhost:8000/docs _(nécessite `ENABLE_DOCS=true` dans `.env`)_

### Application Android (APK)

Le front est aussi empaquetable en application Android, sans rien changer au
site : `frontend/` garde sa sortie `standalone` pour Docker, et l'export
statique n'est qu'un second mode déclenché par `NEXT_OUTPUT=export`, que seul
`mobile/` utilise.

```bash
cd mobile
npm install
./build-apk.sh debug     # → mobile/dist/aifaire-info-1.0.0-debug.apk
```

Les fichiers du front sont **embarqués dans l'APK** : l'application démarre
sans réseau et n'appelle l'API que pour les données. Elle est pour cette API
une origine tierce (`https://localhost`), ce qui impose d'y ajouter cette
origine — voir `mobile/README.md`, section « Prérequis côté serveur : CORS ».

Prérequis : JDK 21 et le SDK Android. Détails, signature d'une version release
et régénération des icônes : [`mobile/README.md`](mobile/README.md).

### Tests (backend)

Suite de tests unitaires hors-ligne (pas de base de données ni de réseau requis) :

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```

Couvre le géocodeur (termes nationaux, articles, alias, régions, DOM-TOM),
l'extracteur (catégorisation/gravité par règles, overrides de source), le
contrat des prompts Mistral (`test_extractor_prompt.py`, `test_brief_prompt.py`)
et le calcul de statut des connecteurs.

**Tests d'intégration** (vraie base PostgreSQL/PostGIS) — ignorés
automatiquement si `TEST_DATABASE_URL` n'est pas défini ; la CI fournit un
service PostGIS. Ils vérifient le SQL réellement émis : pagination, troncature
des résumés, recherche, filtre spatial bbox, endpoint carte, brief local,
upsert d'abonnement push, et la passe de réparation `clean-extractions`.

```bash
TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/faire_test \
  pytest tests/test_integration_api.py
```

**Jeu d'évaluation** (`tests/test_extraction_eval.py`) : corpus annoté rejoué
sans réseau ni LLM, avec seuils de non-régression — permet de retoucher
mots-clés, prompt ou modèle sans régresser à l'aveugle.

### Tests (frontend)

Tests unitaires des fonctions pures (Vitest, environnement jsdom) :

```bash
cd frontend
npm test
```

Couvre la déduction du département depuis le code INSEE (métropole/Corse/DOM/COM),
la logique d'alertes navigateur (`shouldAlert`, persistance localStorage) et la
cohérence des tables de configuration (labels de connecteurs, catégories),
les règles d'affichage de la page d'accueil (`lib/evenements.ts` : fusion du
direct, marqueurs de la carte, fil d'un département) et l'export CSV
(guillemets, neutralisation des formules de tableur).

**Tests de bout en bout** (Playwright, API simulée — ni backend ni base) :

```bash
cd frontend
npm run build && npm run test:e2e
# Environnement fournissant déjà un Chromium : CHROMIUM_PATH=/chemin/vers/chromium npm run test:e2e
```

Couvre les régressions d'interface qu'aucun test unitaire ne voit — hauteur
utile du fil et défilement effectif sur mobile, panneau de brief défilable,
accès aux pages secondaires sur petit écran, pagination et recherche serveur,
contenu des bulles de la carte (résumé chargé à l'ouverture, repli en cas
d'échec, absence de préchargement) — ainsi qu'un audit d'accessibilité
automatisé (axe-core, WCAG 2 A/AA).

`layout.spec.ts` **balaie onze largeurs** de 390 à 1920 px et vérifie que
l'en-tête laisse au moins 55 % de la fenêtre à la carte et au fil. Tester le
mobile et une largeur de bureau ne suffit pas : le défaut d'août 2026 vivait
entre les deux (en-tête de 799 px sur une fenêtre de 900 à 1100 px de large) et
n'était même pas monotone — 1100 px était pire que 1024 et que 1215.

L'en-tête est structuré en **deux bandes** — identité/outils/état d'un côté,
filtres de l'autre — plutôt qu'en une ligne unique où tout se dispute la place.
Mêlés aux boutons, les filtres étaient le seul élément compressible et
absorbaient tout le manque de place. Deux bandes le rendent structurellement
impossible : chacune dispose de la largeur entière et se replie pour son propre
compte, sans seuil de largeur ni `order`.

L'API simulée (`e2e/fixtures.ts`) reproduit fidèlement les **omissions** du
vrai backend : `/events/map` y renvoie, comme en production, des événements
sans résumé ni tags. Une simulation plus généreuse que le serveur valide une
interface qui n'existe pas — c'est ce qui avait laissé passer la régression des
bulles de carte.

### Variables d'environnement backend

Toutes se posent dans le `.env` à la racine, que `docker-compose` transmet au
conteneur (`env_file`). Attention : jusqu'au 22/08/2026, seules les variables
explicitement listées sous `environment:` y parvenaient — dix-huit réglages de
ce tableau, dont `INGEST_HOURS` et `RESPECT_ROBOTS_TXT`, étaient documentés
comme configurables sans l'être réellement. Les valeurs construites par
`docker-compose` (`DATABASE_URL` notamment) restent prioritaires sur le `.env`.

| Variable | Défaut | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://...` | URL PostgreSQL async |
| `APP_ENV` | `development` | `production` active les garde-fous (refuse le mot de passe DB par défaut) |
| `MISTRAL_API_KEY` | _(vide)_ | Clé Mistral AI — extraction + briefs |
| `MISTRAL_MODEL` | `open-mistral-nemo` | Modèle Mistral utilisé. `mistral-small-latest` est sorti du palier gratuit le 03/09/2026 |
| `OLLAMA_BASE_URL` | _(vide)_ | Fallback local si `MISTRAL_API_KEY` absent |
| `OLLAMA_MODEL` | `qwen2.5:1.5b` | Modèle Ollama |
| `METEO_FRANCE_API_KEY` | _(vide)_ | Clé API Météo-France Vigilance |
| `INGEST_API_KEY` | _(vide)_ | Clé POST `/api/ingest/run` (vide = pas d'auth, dev uniquement) |
| `ENABLE_DOCS` | `false` | Swagger `/docs` — mettre `true` en local pour explorer l'API |
| `SCHEDULER_TIMEZONE` | `Europe/Paris` | Timezone APScheduler |
| `INGEST_HOURS` | `7,12,19` | Heures des ingestions complètes (heure locale). Valeurs illisibles ou hors 0-23 ignorées, repli sur le défaut |
| `BRIEF_HOURS` | `9,14,21` | Heures de génération du brief, même format |
| `FILTER_COMMERCIAL_CONTENT` | `true` | Écarte les articles d'affiliation des flux de presse |
| `DEFAULT_SINCE_HOURS` | `48` | Fenêtre d'affichage par défaut |
| `MAX_PRESSE_ARTICLES` | `300` | Plafond d'articles presse neufs traités par cycle (chacun passe par le LLM) — fixe la consommation et la couverture |
| `PRESSE_PART_NATIONALE` | `0.25` | Part maximale du plafond presse accordée aux flux nationaux (sans région) ; le reste va aux 792 flux régionaux, qui rendent les places qu'ils n'occupent pas. `1` = ancien comportement |
| `MISTRAL_CIRCUIT_THRESHOLD` | `5` | Échecs définitifs consécutifs avant suspension des appels (0 = désactivé) |
| `MISTRAL_CIRCUIT_COOLDOWN_SECONDS` | `900` | Durée de la suspension avant nouvelle tentative |
| `BRIEF_MAX_AGE_HOURS` | `30` | Âge du brief au-delà duquel `WEBHOOK_URL` est notifié |
| `FETCH_FULL_ARTICLES` | `true` | Fetch du contenu complet avant extraction IA (désactiver si bande passante limitée) |
| `RESPECT_ROBOTS_TXT` | `true` | Consulte le `robots.txt` de l'hôte avant le fetch d'article (analyse RFC 9309, cache 6 h). Sans effet sur la lecture des flux RSS |
| `CONNECTOR_FETCH_TIMEOUT_SECONDS` | `120` | Timeout fetch par connecteur — au-delà, le connecteur est abandonné sans bloquer les autres |
| `WEBHOOK_URL` | _(vide)_ | URL webhook alertes connecteurs (Discord, Slack, ntfy…) |
| `WEBHOOK_THRESHOLD` | `3` | Nb d'échecs consécutifs déclenchant le webhook |
| `REDIS_URL` | _(vide)_ | Cache Redis optionnel (`redis://redis:6379` en prod) |
| `REDIS_EVENTS_TTL` | `120` | TTL cache API événements (secondes) |
| `MAX_SSE_CONNECTIONS` | `100` | Plafond de flux SSE `/events/stream` simultanés (au-delà : 503, repli polling) |
| `FEED_FAILURE_THRESHOLD` | `3` | Échecs consécutifs avant mise à l'écart d'un flux RSS (circuit-breaker) |
| `HEALTHZ_MAX_DATA_AGE_HOURS` | `26` | `/healthz` passe unhealthy si aucun événement ingéré depuis ce délai |
| `HEALTHZ_SCHEDULER_GRACE_MINUTES` | `60` | Retard toléré sur la prochaine ingestion planifiée avant unhealthy |
| `HEALTHZ_BOOT_GRACE_MINUTES` | `30` | Fenêtre post-démarrage sans exigence de fraîcheur (ingestion initiale en cours) |
| `HOURLY_ALERT_INGESTION` | `true` | Passage horaire des sources d'alerte (météo, crues, séismes, SNCF, Bison Futé, OpenSky) sans coût LLM |
| `LOG_DIR` | _(vide)_ | Répertoire de logs persistants (rotation 5×10 Mo) ; `/app/logs` en prod |
| `FEED_SKIP_RUNS` | `8` | Nb de cycles d'ingestion pendant lesquels un flux mort est sauté avant re-test |
| `CORS_ORIGINS` | `*` | Origines CORS autorisées (séparées par virgule). `*` neutralisé en production ; ajouter `https://localhost` pour l'APK Android |
| `LOG_LEVEL` | `INFO` | Niveau de journalisation |
| `MAX_EVENTS_LIMIT` | `1000` | Plafond du paramètre `limit` de `/events` |
| `DEFAULT_EVENTS_LIMIT` | `500` | `limit` de `/events` quand il n'est pas fourni |
| `MISTRAL_MAX_RETRIES` | `4` | Tentatives par appel Mistral (reprise sur 429 avec `Retry-After`) ; `1` désactive la reprise |
| `MISTRAL_MAX_CONCURRENCY` | `4` | Appels Mistral simultanés |
| `MISTRAL_MIN_INTERVAL_SECONDS` | `1.0` | Espacement minimal entre deux appels Mistral — le vrai garde-fou contre les 429 |
| `FEED_HOST_MIN_INTERVAL_SECONDS` | `0.3` | Intervalle minimal entre deux requêtes vers un même hôte de flux RSS |
| `VAPID_PUBLIC_KEY` | _(vide)_ | Clé publique Web Push (voir *Notifications Web Push*) |
| `VAPID_PRIVATE_KEY` | _(vide)_ | Clé privée Web Push — jamais commitée |
| `VAPID_CONTACT_EMAIL` | _(vide)_ | Contact exigé par la spécification VAPID |
| `GIT_SHA` | _(vide)_ | Commit déployé, exposé par `GET /` (diagnostic « quelle version tourne ? ») |

## Production (Docker Compose)

```bash
MISTRAL_API_KEY=... \
INGEST_API_KEY=... \
NEXT_PUBLIC_API_BASE_URL=https://api.faire.info/api \
docker compose up -d
```

### Redéploiement (`deploy.sh`)

Pour mettre à jour un serveur existant, le script `deploy.sh` enchaîne
`pull → build → recreate` et **refuse de valider** si `APP_ENV` n'est pas
`production` (avant *et* après recréation) ou si un conteneur ne devient pas
`healthy` — de quoi éviter un `.env` resté en `development`. Il exporte aussi
`GIT_SHA` pour que `GET /` reflète le commit déployé.

```bash
cd /opt/aifaire
./deploy.sh                 # pull + build/recreate backend & frontend
./deploy.sh backend         # ne (re)construit que le backend
SKIP_PULL=1 ./deploy.sh     # déploie l'état local sans git pull
ALLOW_DEV=1  ./deploy.sh    # autorise un déploiement hors production (dev)
SKIP_NGINX=1 ./deploy.sh    # ne vérifie pas la configuration nginx servie
```

**nginx ne se recharge pas, il se recrée.** `docker-compose.yml` monte *un
fichier* (`./nginx/nginx.conf:/etc/nginx/conf.d/default.conf:ro`), et un bind
mount de fichier unique est attaché à l'inode, pas au chemin. Or `git pull` ne
modifie pas un fichier en place : il écrit un temporaire et le renomme
par-dessus. Le conteneur continue donc de lire l'ancien fichier, et
`nginx -s reload` recharge fidèlement… l'ancienne configuration, en répondant
`signal process started`. Un durcissement de CSP est resté inappliqué de cette
façon le 30/08/2026, sans qu'aucune commande ne le signale.

`deploy.sh` compare désormais le fichier **dans le conteneur** à celui du dépôt
et recrée nginx quand ils diffèrent — après avoir validé la nouvelle
configuration dans un conteneur jetable, pour qu'une erreur de syntaxe fasse
échouer le déploiement au lieu de faire tomber le site. En cas d'intervention
manuelle, le bon geste est :

```bash
docker compose up -d --force-recreate --no-deps nginx
curl -sI http://127.0.0.1:8088/ | grep -i content-security-policy   # vérifier le SERVI
```

## Architecture des composants backend

```
app/
├── connectors/      # Collecteurs de données (1 fichier = 1 source)
│   ├── base.py      # Classe abstraite BaseConnector
│   ├── meteo_france.py
│   ├── vigicrues.py
│   ├── renass.py    # USGS FDSNWS
│   ├── presse_rss.py  # Collecte RSS : dédup, ETag, limite par hôte, plafond sur les neufs
│   └── presse_feeds.py  # Les 848 flux (données), avec l'historique de chaque ajout/retrait
├── pipeline/
│   ├── extractor.py # Mistral AI + fallback Ollama + fallback règles (cache SHA256)
│   ├── geocoder.py  # BAN (communes) + centroïdes départementaux statiques + tables régions/DOM-TOM (cache 1024)
│   ├── ingestor.py  # Orchestrateur — fetch → extract → geocode → upsert
│   ├── brief.py     # Génération brief quotidien (Mistral)
│   ├── freshness.py # Alerte webhook si plus rien n'est ingéré (staleness)
│   ├── stats.py     # Agrégats quotidiens daily_stats (avant purge)
│   ├── purge.py     # TTL par source (36h–30j)
│   └── scheduler.py # APScheduler — ingestions 7h/12h/19h + alertes horaires, briefs 9h/14h/21h, purge 3h
├── api/routes/
│   ├── events.py    # GET /events, GET /events/{id}, POST /ingest/run
│   └── health.py    # GET /health (statut connecteurs + prochain run)
└── models.py        # ORM SQLAlchemy (Event + ConnectorStatus)
```

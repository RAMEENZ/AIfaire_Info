/**
 * Calculs sur les listes d'événements de la page d'accueil.
 *
 * Fonctions pures sorties de page.tsx pour être testées : chacune porte une
 * règle d'affichage qui, dans le composant, ne pouvait être vérifiée que par
 * les tests de bout en bout.
 */
import { concerneLeDepartement } from "./departments";
import { Categorie, Event } from "./types";

const estLocalise = (e: Event) => e.lieu_lat !== null && e.lieu_lon !== null;

/** Fil complet : les arrivées en direct (SSE) en tête, sans doublon. */
export function fusionnerDirect(base: Event[], direct: Event[]): Event[] {
  if (direct.length === 0) return base;
  const existants = new Set(base.map((e) => e.id));
  const neufs = direct.filter((e) => !existants.has(e.id));
  return neufs.length > 0 ? [...neufs, ...base] : base;
}

/**
 * Marqueurs de la carte : sa source dédiée (`/events/map`, complète, sans
 * pagination), à défaut les événements localisés du fil ; les arrivées en
 * direct localisées y sont ajoutées sans attendre le prochain cycle.
 */
export function marqueursCarte(carte: Event[] | undefined, fil: Event[], direct: Event[]): Event[] {
  const base = carte ?? fil.filter(estLocalise);
  const connus = new Set(base.map((e) => e.id));
  const directLocalises = direct.filter((e) => !connus.has(e.id) && estLocalise(e));
  return directLocalises.length > 0 ? [...directLocalises, ...base] : base;
}

/** Événements sans point sur la carte : nationaux ou non localisés. */
export function evenementsNationaux(events: Event[]): Event[] {
  return events.filter((e) => e.lieu_niveau === "national" || (e.lieu_lat === null && e.lieu_lon === null));
}

/** Événements d'un département, et régionaux de sa région (concerneLeDepartement). */
export function evenementsDuDepartement(events: Event[], dept: string | null): Event[] {
  if (!dept) return [];
  return events.filter((e) => concerneLeDepartement(e, dept));
}

/**
 * Fil filtré quand un département est sélectionné : ses événements et les
 * nationaux, qui concernent tout le monde. La carte, elle, garde tout.
 */
export function evenementsDuFil(events: Event[], dept: string | null): Event[] {
  if (!dept) return events;
  return events.filter((e) => concerneLeDepartement(e, dept) || e.lieu_niveau === "national");
}

/**
 * Fil d'un département : le fil général complété par les événements du
 * département chargés à part (`/events?dept=`), sans doublon.
 *
 * Le fil général n'est que la première page des événements de TOUTE la
 * France (200) : filtré côté navigateur, il ne laissait à un département que
 * sa part de ces 200 — souvent deux ou trois, alors que la base en comptait
 * bien davantage. L'ordre importe peu, le fil trie lui-même.
 */
export function avecEvenementsDuDepartement(events: Event[], duDepartement: Event[] | undefined): Event[] {
  if (!duDepartement || duDepartement.length === 0) return events;
  const connus = new Set(events.map((e) => e.id));
  const manquants = duDepartement.filter((e) => !connus.has(e.id));
  return manquants.length > 0 ? [...events, ...manquants] : events;
}

export function compterParCategorie(events: Event[]): Partial<Record<Categorie, number>> {
  const counts: Partial<Record<Categorie, number>> = {};
  for (const e of events) counts[e.categorie] = (counts[e.categorie] ?? 0) + 1;
  return counts;
}

/** Date de publication la plus récente (indicateur de fraîcheur), ou null. */
export function publicationLaPlusRecente(events: Event[]): string | null {
  if (events.length === 0) return null;
  return events.reduce(
    (latest, e) => (e.date_publication > latest ? e.date_publication : latest),
    events[0].date_publication
  );
}

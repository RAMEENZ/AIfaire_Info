/**
 * Calculs sur les listes d'événements de la page d'accueil.
 *
 * Fonctions pures sorties de page.tsx pour être testées : chacune porte une
 * règle d'affichage qui, dans le composant, ne pouvait être vérifiée que par
 * les tests de bout en bout.
 */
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

/** Événements d'un département (préfixe du code INSEE). */
export function evenementsDuDepartement(events: Event[], dept: string | null): Event[] {
  if (!dept) return [];
  return events.filter((e) => e.lieu_code_insee?.startsWith(dept) ?? false);
}

/**
 * Fil filtré quand un département est sélectionné : ses événements et les
 * nationaux, qui concernent tout le monde. La carte, elle, garde tout.
 */
export function evenementsDuFil(events: Event[], dept: string | null): Event[] {
  if (!dept) return events;
  return events.filter(
    (e) => (e.lieu_code_insee?.startsWith(dept) ?? false) || e.lieu_niveau === "national"
  );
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

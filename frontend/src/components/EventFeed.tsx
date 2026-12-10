"use client";

import { useEffect, useRef, useState } from "react";
import { format, formatDistanceToNow, parseISO } from "date-fns";
import { fr } from "date-fns/locale";

import { ALL_CATEGORIES, API_BASE_URL, CATEGORY_CONFIG, GRAVITE_CONFIG, SOURCE_LABELS, permalienEvenement, readableTextColor, varsCategorie } from "@/lib/constants";
import { SORT_OPTIONS, SortMode, sortComparator } from "@/lib/sortEvents";
import { ecrireStockage, lireStockage } from "@/lib/stockage";
import { frappeDansUnChamp, raccourcisActifs } from "@/lib/raccourcis";
import { partager } from "@/lib/partage";
import { toast } from "@/lib/toast";
import { basculerFavori, estFavori } from "@/lib/favoris";
import { Categorie, Event } from "@/lib/types";
import { IconeRepere } from "./Icones";

type Tab = "all" | "local" | "national";

const PAGE_SIZE = 50;

const GRAVITE_BORDER: Record<number, string> = {
  0: "transparent",
  1: "#F59E0B",
  2: "#F97316",
  3: "#EF4444",
};

interface EventFeedProps {
  events: Event[];
  isLoading: boolean;
  error?: Error | null;
  selectedEventId?: string | null;
  onSelectEvent?: (event: Event) => void;
  onRetry?: () => void;
  /** Requête déjà transmise au serveur (voir `matchesSearch`). */
  serverQuery?: string;
  liveEventIds?: Set<string>;
  /** Remonte la recherche (anti-rebondie) pour interroger le serveur. */
  onSearchChange?: (q: string) => void;
  /** Nombre total d'événements correspondant aux filtres, côté serveur. */
  totalAvailable?: number;
  hasMore?: boolean;
  loadingMore?: boolean;
  moreError?: boolean;
  onLoadMore?: () => void;
  /** Rafraîchissement déclenché par le geste de tirage (mobile). */
  onRefresh?: () => void;
}

/** Délai avant d'interroger le serveur : évite une requête par frappe. */
const SEARCH_DEBOUNCE_MS = 400;

function formatRelative(iso: string): string {
  try {
    return formatDistanceToNow(parseISO(iso), { locale: fr, addSuffix: true });
  } catch {
    return iso;
  }
}

function sourceLabelOf(event: Event): string {
  return event.source === "presse_rss" && event.auteur
    ? event.auteur
    : SOURCE_LABELS[event.source] ?? event.source;
}

interface CollapsedEvent {
  event: Event;
  duplicates: Event[];
}

function collapseByCluster(events: Event[]): CollapsedEvent[] {
  const result: CollapsedEvent[] = [];
  const representativeIndex = new Map<string, number>();

  for (const event of events) {
    if (event.cluster_id === null) {
      result.push({ event, duplicates: [] });
      continue;
    }
    const existing = representativeIndex.get(event.cluster_id);
    if (existing === undefined) {
      representativeIndex.set(event.cluster_id, result.length);
      result.push({ event, duplicates: [] });
    } else {
      const rep = result[existing];
      const alreadyListed =
        rep.event.source_url === event.source_url ||
        rep.duplicates.some((d) => d.source_url === event.source_url);
      if (!alreadyListed) {
        rep.duplicates.push(event);
      }
    }
  }

  return result;
}

function ShareButton({ eventId, eventTitle }: { eventId: string; eventTitle?: string }) {
  const [copied, setCopied] = useState(false);
  const handleShare = (e: React.MouseEvent) => {
    e.stopPropagation();
    const url = permalienEvenement(eventId);
    partager({ title: eventTitle ?? "Événement — (ai)Faire Info", url })
      .then((result) => {
        if (result === "copied" || result === "shared") {
          setCopied(true);
          setTimeout(() => setCopied(false), 1500);
          if (result === "copied") toast("Lien copié dans le presse-papiers ✓", "success");
        }
      })
      .catch(() => {});
  };
  return (
    <button
      onClick={handleShare}
      title="Copier le lien vers cet événement"
      aria-label="Copier le lien vers cet événement"
      className="text-gray-500 dark:text-gray-400 hover:text-blue-500 transition-colors shrink-0"
    >
      {copied ? (
        <span className="text-green-500 text-[10px] font-semibold">✓</span>
      ) : (
        <svg className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M8.684 13.342C8.886 12.938 9 12.482 9 12c0-.482-.114-.938-.316-1.342m0 2.684a3 3 0 110-2.684m0 2.684l6.632 3.316m-6.632-6l6.632-3.316m0 0a3 3 0 105.367-2.684 3 3 0 00-5.367 2.684zm0 9.316a3 3 0 105.368 2.684 3 3 0 00-5.368-2.684z" />
        </svg>
      )}
    </button>
  );
}

function FavButton({ event }: { event: Event }) {
  const [fav, setFav] = useState(false);
  useEffect(() => setFav(estFavori(event.id)), [event.id]);
  return (
    <button
      onClick={(e) => {
        e.stopPropagation();
        const nouveau = basculerFavori(event);
        setFav(nouveau);
        toast(nouveau ? "Ajouté aux favoris ★" : "Retiré des favoris", "success");
      }}
      title={fav ? "Retirer des favoris" : "Ajouter aux favoris"}
      aria-label={fav ? "Retirer des favoris" : "Ajouter aux favoris"}
      aria-pressed={fav}
      className={`shrink-0 transition-colors ${fav ? "text-yellow-500" : "text-gray-400 dark:text-gray-500 hover:text-yellow-500"}`}
    >
      <svg className="w-3 h-3" fill={fav ? "currentColor" : "none"} stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M11.48 3.499a.562.562 0 011.04 0l2.125 5.111a.563.563 0 00.475.345l5.518.442c.499.04.701.663.321.988l-4.204 3.602a.563.563 0 00-.182.557l1.285 5.385a.562.562 0 01-.84.61l-4.725-2.885a.563.563 0 00-.586 0L6.982 20.54a.562.562 0 01-.84-.61l1.285-5.386a.562.562 0 00-.182-.557l-4.204-3.602a.563.563 0 01.321-.988l5.518-.442a.563.563 0 00.475-.345L11.48 3.5z" />
      </svg>
    </button>
  );
}

function EventCard({
  event,
  isLive,
  selected,
  onSelect,
  activeTag,
  onTagClick,
  compact = false,
  duplicates = [],
}: {
  event: Event;
  isLive?: boolean;
  selected?: boolean;
  onSelect?: (event: Event) => void;
  activeTag?: string | null;
  onTagClick?: (tag: string) => void;
  compact?: boolean;
  duplicates?: Event[];
}) {
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const catConfig = CATEGORY_CONFIG[event.categorie];
  const sourceLabel = sourceLabelOf(event);
  const duplicateCount = duplicates.length;
  const isLocalized = event.lieu_lat !== null && event.lieu_lon !== null;
  const borderColor = GRAVITE_BORDER[event.gravite] ?? "transparent";

  const toggleSources = (e: React.MouseEvent) => {
    e.stopPropagation();
    e.preventDefault();
    setSourcesOpen((open) => !open);
  };

  return (
    <article
      id={`event-card-${event.id}`}
      className={`px-4 border-b border-gray-100 dark:border-gray-700 transition-colors cursor-pointer ${
        compact ? "py-1.5" : "py-3"
      } ${
        selected ? "bg-blue-50 dark:bg-blue-900/30 hover:bg-blue-100 dark:hover:bg-blue-900/40" : "hover:bg-gray-50 dark:hover:bg-gray-700/50"
      }`}
      style={{ borderLeft: `3px solid ${borderColor}` }}
      onClick={() => onSelect?.(event)}
    >
      <a
        href={event.source_url}
        target="_blank"
        rel="noopener noreferrer"
        className="block group"
      >
        {/* Carte sélectionnée = dépliée : titre et résumé complets, détails. */}
        <p className={`text-sm font-medium text-gray-900 dark:text-gray-100 group-hover:text-blue-700 leading-snug ${selected ? "" : "line-clamp-2"}`}>
          {event.titre}
        </p>
      </a>

      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
        {isLive && (
          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-[var(--radius)] text-[10px] font-semibold bg-green-100 dark:bg-green-900/40 text-green-700 dark:text-green-300 uppercase tracking-wide">
            <span className="w-1.5 h-1.5 rounded-full bg-green-500 animate-pulse" />
            Nouveau
          </span>
        )}
        <span
          data-cat={event.categorie}
          className="cat-plein inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[var(--radius)] text-xs font-medium"
          style={varsCategorie(event.categorie)}
        >
          {catConfig?.icon}{" "}
          <span className="hidden sm:inline">{catConfig?.label ?? event.categorie}</span>
        </span>

        {event.gravite >= 1 && (
          <span
            className="inline-flex items-center px-1.5 py-0.5 rounded-[var(--radius)] text-xs font-medium"
            style={{ backgroundColor: GRAVITE_CONFIG[event.gravite]?.color ?? "#6B7280", color: readableTextColor(GRAVITE_CONFIG[event.gravite]?.color ?? "#6B7280") }}
          >
            {GRAVITE_CONFIG[event.gravite]?.label}
          </span>
        )}

        {isLocalized && event.lieu_nom && event.lieu_nom !== "national" && (
          <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-[var(--radius)] bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 text-xs">
            <svg className="w-3 h-3 shrink-0" fill="currentColor" viewBox="0 0 20 20">
              <path fillRule="evenodd" d="M5.05 4.05a7 7 0 119.9 9.9L10 18.9l-4.95-4.95a7 7 0 010-9.9zM10 11a2 2 0 100-4 2 2 0 000 4z" clipRule="evenodd" />
            </svg>
            {event.lieu_nom}
          </span>
        )}

        {!isLocalized && event.lieu_nom && event.lieu_nom !== "national" && (
          <span className="inline-flex items-center px-1.5 py-0.5 rounded-[var(--radius)] bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300 text-xs">
            {event.lieu_nom}
          </span>
        )}

        {event.resume_ia && !compact && (
          <p className={`w-full text-xs text-gray-500 dark:text-gray-400 mt-0.5 ${selected ? "" : "line-clamp-2"}`}>
            {event.resume_ia}
          </p>
        )}

        {/* Détails supplémentaires quand la carte est dépliée */}
        {selected && (
          <div className="w-full mt-1.5 pt-1.5 border-t border-blue-100 dark:border-blue-800 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-gray-500 dark:text-gray-400">
            {event.lieu_niveau && event.lieu_niveau !== "national" && (
              <span>
                Localisation : {event.lieu_niveau}
                {event.lieu_confiance_geo > 0 && ` (confiance ${Math.round(event.lieu_confiance_geo * 100)} %)`}
              </span>
            )}
            <span>
              Publié le{" "}
              {(() => {
                try { return format(parseISO(event.date_publication), "d MMMM yyyy 'à' HH:mm", { locale: fr }); }
                catch { return event.date_publication; }
              })()}
            </span>
            <a
              href={event.source_url}
              target="_blank"
              rel="noopener noreferrer"
              onClick={(ev) => ev.stopPropagation()}
              className="text-blue-600 dark:text-blue-400 hover:underline font-medium"
            >
              Lire l'article →
            </a>
            {event.lieu_lat !== null && event.lieu_lon !== null && (
              <a
                href={`https://www.google.com/maps?q=${event.lieu_lat},${event.lieu_lon}`}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(ev) => ev.stopPropagation()}
                className="text-gray-500 dark:text-gray-400 hover:text-blue-600 dark:hover:text-blue-400 hover:underline"
                title="Voir le lieu sur Google Maps (nouvel onglet)"
              >
                <IconeRepere className="w-2.5 h-2.5 inline -mt-0.5 mr-0.5" />
                Google Maps
              </a>
            )}
          </div>
        )}

        {event.tags && event.tags.length > 0 && (
          <div className="w-full flex flex-wrap gap-1 mt-1">
            {event.tags.slice(0, 4).map((tag) => (
              <button
                key={tag}
                onClick={(ev) => { ev.stopPropagation(); onTagClick?.(tag); }}
                className={`px-1 py-0.5 rounded text-xs leading-none transition-colors ${
                  activeTag === tag
                    ? "bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 font-medium"
                    : "bg-gray-100 dark:bg-gray-700 text-gray-500 dark:text-gray-400 hover:bg-gray-200 dark:hover:bg-gray-600"
                }`}
              >
                #{tag}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="mt-1.5 flex items-center justify-between gap-2 text-xs text-gray-500 dark:text-gray-400">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="inline-block px-1.5 py-0.5 rounded-[var(--radius)] bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300 font-medium shrink-0 truncate max-w-[120px]">
            {sourceLabel}
          </span>
          {duplicateCount > 0 && (
            <button
              onClick={toggleSources}
              aria-expanded={sourcesOpen}
              title={sourcesOpen ? "Masquer les autres sources" : "Afficher les autres sources"}
              className="inline-block px-1.5 py-0.5 rounded-[var(--radius)] bg-gray-100 dark:bg-gray-700 text-gray-500 dark:text-gray-400 hover:bg-gray-200 dark:hover:bg-gray-600 transition-colors shrink-0"
            >
              +{duplicateCount} {duplicateCount > 1 ? "autres sources" : "autre source"}
            </button>
          )}
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <time
            dateTime={event.date_publication}
            className="text-right"
            title={(() => {
              try { return format(parseISO(event.date_publication), "d MMM yyyy HH:mm", { locale: fr }); }
              catch { return event.date_publication; }
            })()}
          >
            {formatRelative(event.date_publication)}
          </time>
          <ShareButton eventId={event.id} eventTitle={event.titre} />
          <FavButton event={event} />
        </div>
      </div>

      {duplicateCount > 0 && sourcesOpen && (
        <ul className="mt-1.5 space-y-1 border-t border-gray-100 dark:border-gray-700 pt-1.5">
          {duplicates.map((dup) => (
            <li key={dup.id} className="flex items-center gap-1.5 text-xs text-gray-500 dark:text-gray-400">
              <span className="truncate">{sourceLabelOf(dup)}</span>
              <a
                href={dup.source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="shrink-0 text-gray-500 dark:text-gray-400 hover:text-gray-600 dark:hover:text-gray-300"
                title="Ouvrir l'article"
                onClick={(ev) => ev.stopPropagation()}
              >
                <svg className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
                </svg>
              </a>
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

function AlertBanner({ events, onSelect }: { events: Event[]; onSelect?: (e: Event) => void }) {
  const allUrgent = events
    .filter((e) => e.gravite >= 2)
    .sort((a, b) => b.gravite - a.gravite || new Date(b.date_publication).getTime() - new Date(a.date_publication).getTime());
  const urgent = allUrgent.slice(0, 4);
  const totalUrgent = allUrgent.length;

  if (totalUrgent === 0) return null;

  const hasCritical = allUrgent.some((e) => e.gravite >= 3);
  const bg = hasCritical ? "bg-red-50 dark:bg-red-900/30 border-red-200 dark:border-red-800" : "bg-orange-50 dark:bg-orange-900/30 border-orange-200 dark:border-orange-800";
  const titleColor = hasCritical ? "text-red-700 dark:text-red-300" : "text-orange-700 dark:text-orange-300";
  const textColor = hasCritical ? "text-red-800 dark:text-red-200 hover:text-red-600" : "text-orange-800 dark:text-orange-200 hover:text-orange-600";

  return (
    <div className={`px-3 py-2 border-b ${bg}`}>
      <p className={`text-xs font-semibold mb-1.5 flex items-center gap-1 ${titleColor}`}>
        <svg className="w-3.5 h-3.5 shrink-0" fill="currentColor" viewBox="0 0 20 20">
          <path fillRule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clipRule="evenodd" />
        </svg>
        {totalUrgent} alerte{totalUrgent > 1 ? "s" : ""} importante{totalUrgent > 1 ? "s" : ""}
        {totalUrgent > 2 && <span className="font-normal"> (les plus graves)</span>}
      </p>
      <ul className="space-y-1">
        {urgent.map((e, i) => (
          // Mobile : 2 alertes au lieu de 4 — le bandeau occupait 115 px sur
          // les ~550 px de la colonne, au détriment du fil lui-même.
          <li key={e.id} className={`${i < 2 ? "flex" : "hidden md:flex"} items-center gap-1.5`}>
            <span
              className="w-1.5 h-1.5 rounded-full shrink-0"
              style={{ backgroundColor: GRAVITE_CONFIG[e.gravite]?.color }}
            />
            <button
              className={`text-xs line-clamp-1 text-left flex-1 min-w-0 ${textColor} hover:underline`}
              onClick={() => onSelect?.(e)}
            >
              {e.titre}
            </button>
            <a
              href={e.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="shrink-0 text-gray-500 dark:text-gray-400 hover:text-gray-600 dark:hover:text-gray-300"
              title="Ouvrir l'article"
              onClick={(ev) => ev.stopPropagation()}
            >
              <svg className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
              </svg>
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}

function CategoryFilterBar({
  activeCategories,
  onToggle,
  onClear,
  eventCounts,
}: {
  activeCategories: Set<Categorie>;
  onToggle: (cat: Categorie) => void;
  onClear: () => void;
  eventCounts: Partial<Record<Categorie, number>>;
}) {
  return (
    <div className="px-2 py-1.5 border-b border-gray-100 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/40">
      <div className="flex items-center justify-between mb-1">
        <span className="text-[10px] text-gray-500 dark:text-gray-400 font-medium uppercase tracking-wide">Catégories</span>
        {activeCategories.size > 0 && (
          <button onClick={onClear} className="text-[10px] text-blue-500 hover:underline">
            Effacer
          </button>
        )}
      </div>
      <div className="flex flex-wrap gap-1">
        {ALL_CATEGORIES.map((cat) => {
          const cfg = CATEGORY_CONFIG[cat];
          const active = activeCategories.has(cat);
          const count = eventCounts[cat] ?? 0;
          if (count === 0 && !active) return null;
          return (
            // Même style que les pastilles de l'en-tête : teinte = retenue.
            // (Le blanc sur fond plein tombait à 2,1:1 sur l'ambre d'Énergie.)
            <button
              key={cat}
              onClick={() => onToggle(cat)}
              title={cfg.label}
              aria-pressed={active}
              data-cat={cat}
              className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-xs font-medium transition-colors ${
                active
                  ? "cat-teinte text-gray-800 dark:text-gray-100"
                  : "bg-white dark:bg-gray-800 text-gray-500 dark:text-gray-400 border-gray-200 dark:border-gray-700 hover:border-gray-300"
              }`}
              style={varsCategorie(cat)}
            >
              <span className={active ? "" : "grayscale opacity-60"} aria-hidden="true">{cfg.icon}</span>
              <span className="sr-only sm:not-sr-only">{cfg.label}</span>
              {count > 0 && <span className={active ? "text-gray-500 dark:text-gray-400" : "opacity-60"}>{count}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export default function EventFeed({
  events,
  isLoading,
  error,
  selectedEventId,
  onSelectEvent,
  onRetry,
  serverQuery,
  liveEventIds,
  onSearchChange,
  totalAvailable = 0,
  hasMore = false,
  loadingMore = false,
  moreError = false,
  onLoadMore,
  onRefresh,
}: EventFeedProps) {
  const [tab, setTab] = useState<Tab>("all");
  const [sortMode, setSortMode] = useState<SortMode>("gravite");
  const [search, setSearch] = useState("");
  const [activeTag, setActiveTag] = useState<string | null>(null);
  const [activeCategories, setActiveCategories] = useState<Set<Categorie>>(new Set());
  const [showFilters, setShowFilters] = useState(false);
  const [compactMode, setCompactMode] = useState(false);
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);
  const [suggestions, setSuggestions] = useState<{ type: string; label: string; count: number }[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [suggestionActive, setSuggestionActive] = useState(-1);
  // Libellé que l'on vient de choisir : la recherche change, mais il ne faut
  // pas relancer une suggestion qui proposerait… ce même libellé.
  const suggestionChoisieRef = useRef<string | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  // Tri mémorisé entre les visites. Chargé dans un effet (et non dans
  // l'initialiseur d'état) : le composant est pré-rendu côté serveur où
  // localStorage n'existe pas.
  useEffect(() => {
    const stored = lireStockage("faire-info-sort");
    if (stored === "gravite" || stored === "recent" || stored === "pertinence") {
      setSortMode(stored);
    }
    const storedCompact = lireStockage("faire-info-compact");
    if (storedCompact === "1") setCompactMode(true);
  }, []);

  const changeSortMode = (mode: SortMode) => {
    setSortMode(mode);
    // `ecrireStockage` absorbe déjà l'échec d'écriture (quota, mode privé) :
    // plus de try/catch ici.
    ecrireStockage("faire-info-sort", mode);
  };

  useEffect(() => {
    if (activeTag && !events.some((e) => e.tags?.includes(activeTag))) {
      setActiveTag(null);
    }
  }, [events, activeTag]);

  // Recherche : le filtre local ci-dessous reste (réactivité immédiate), mais
  // la requête est aussi envoyée au serveur après un temps de pause — sinon on
  // ne cherchait que dans la page courante, et « incendie Gard » ne trouvait
  // rien si l'événement n'y figurait pas.
  useEffect(() => {
    if (!onSearchChange) return;
    const t = setTimeout(() => onSearchChange(search.trim()), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [search, onSearchChange]);

  // Autocomplétion : suggère les lieux fréquents correspondant au préfixe tapé.
  // La liste ne s'ouvre que si le champ a le focus (une recherche venue de
  // l'URL ne doit pas déplier une liste sous un champ inactif), et une réponse
  // arrivée après une frappe plus récente est ignorée (requête annulée).
  useEffect(() => {
    const q = search.trim();
    setSuggestionActive(-1);
    if (q.length < 2 || q === suggestionChoisieRef.current) {
      setSuggestions([]);
      setShowSuggestions(false);
      return;
    }
    suggestionChoisieRef.current = null;
    const ctrl = new AbortController();
    const t = setTimeout(() => {
      fetch(`${API_BASE_URL}/search/suggestions?q=${encodeURIComponent(q)}&limit=6`, { signal: ctrl.signal })
        .then((r) => (r.ok ? r.json() : { suggestions: [] }))
        .then((data: { suggestions?: { type: string; label: string; count: number }[] }) => {
          // Proposer exactement ce qui est déjà tapé n'apporte rien.
          const utiles = (data.suggestions ?? []).filter(
            (x) => x.label.toLowerCase() !== q.toLowerCase(),
          );
          setSuggestions(utiles);
          setShowSuggestions(document.activeElement === searchInputRef.current);
        })
        .catch(() => {});
    }, 250);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [search]);

  const choisirSuggestion = (label: string) => {
    suggestionChoisieRef.current = label;
    setSearch(label);
    setShowSuggestions(false);
    setSuggestionActive(-1);
  };

  const listeOuverte = showSuggestions && suggestions.length > 0;

  // ── Tirer pour rafraîchir (mobile) ──────────────────────────────────────
  // Ne s'arme qu'en haut de liste et sur un geste tactile franchement
  // vertical, pour ne pas gêner le défilement normal.
  const [pullDistance, setPullDistance] = useState(0);
  const pullStartRef = useRef<number | null>(null);
  const PULL_TRIGGER_PX = 70;

  const handleTouchStart = (e: React.TouchEvent) => {
    if (!onRefresh) return;
    const el = listRef.current;
    pullStartRef.current = el && el.scrollTop <= 0 ? e.touches[0].clientY : null;
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (pullStartRef.current === null) return;
    const delta = e.touches[0].clientY - pullStartRef.current;
    // Résistance : le doigt parcourt plus de distance que l'indicateur.
    setPullDistance(delta > 0 ? Math.min(delta * 0.45, PULL_TRIGGER_PX + 25) : 0);
  };

  const handleTouchEnd = () => {
    if (pullDistance >= PULL_TRIGGER_PX) onRefresh?.();
    pullStartRef.current = null;
    setPullDistance(0);
  };

  // Réinitialise la pagination quand les filtres ou le tri changent.
  useEffect(() => {
    setVisibleCount(PAGE_SIZE);
  }, [tab, search, activeTag, activeCategories, sortMode]);

  useEffect(() => {
    if (selectedEventId == null) return;
    const el = document.getElementById(`event-card-${selectedEventId}`);
    el?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [selectedEventId]);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const inInput = frappeDansUnChamp();
      if (e.key === "/" && !inInput && raccourcisActifs()) {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (
        e.key === "Escape" &&
        document.activeElement === searchInputRef.current &&
        // Déjà traitée par le champ (fermeture de la liste de suggestions).
        // stopPropagation n'y suffit pas : Next monte React sur `document`,
        // le même nœud que cet écouteur.
        !e.defaultPrevented
      ) {
        setSearch("");
        searchInputRef.current?.blur();
      } else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !inInput && onSelectEvent) {
        e.preventDefault();
        const cards = Array.from(document.querySelectorAll<HTMLElement>("[id^='event-card-']"));
        if (cards.length === 0) return;
        const sortedIds = cards.map((el) => el.id.replace("event-card-", ""));
        const currentIdx = selectedEventId ? sortedIds.indexOf(selectedEventId) : -1;
        const nextIdx =
          e.key === "ArrowDown"
            ? Math.min(currentIdx + 1, sortedIds.length - 1)
            : Math.max(currentIdx - 1, 0);
        if (nextIdx !== currentIdx && nextIdx >= 0) {
          cards[nextIdx].click();
        }
      }
    };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedEventId]);

  const searchLower = search.trim().toLowerCase();

  // Le filtre local ne sert QUE pendant l'anti-rebond, tant que la frappe n'a
  // pas encore atteint le serveur. Une fois la requête partie et la réponse
  // reçue, la liste EST le résultat de la recherche serveur : la refiltrer
  // masquait des résultats légitimes, car le résumé reçu dans la liste est
  // tronqué à 220 caractères alors que le serveur cherche dans le texte
  // intégral. Un mot situé au-delà était trouvé côté serveur puis éliminé côté
  // client — « aucun événement » sur une recherche qui en avait trouvé.
  const rechercheServeurAJour = onSearchChange !== undefined && serverQuery === search.trim();

  const matchesSearch = (e: Event) => {
    if (!searchLower || rechercheServeurAJour) return true;
    return (
      e.titre.toLowerCase().includes(searchLower) ||
      (e.lieu_nom?.toLowerCase().includes(searchLower) ?? false) ||
      (e.resume_ia?.toLowerCase().includes(searchLower) ?? false) ||
      (e.auteur?.toLowerCase().includes(searchLower) ?? false) ||
      (e.tags?.some((t) => t.toLowerCase().includes(searchLower)) ?? false)
    );
  };

  const searchFiltered = events
    .filter(matchesSearch)
    .filter((e) => !activeTag || (e.tags?.includes(activeTag) ?? false))
    .filter((e) => activeCategories.size === 0 || activeCategories.has(e.categorie));

  const localCount = searchFiltered.filter((e) => e.lieu_lat !== null && e.lieu_lon !== null).length;
  const nationalCount = searchFiltered.length - localCount;

  const filtered = searchFiltered.filter((e) => {
    if (tab === "local") return e.lieu_lat !== null && e.lieu_lon !== null;
    if (tab === "national") return e.lieu_lat === null || e.lieu_lon === null;
    return true;
  });

  const sorted = [...filtered].sort(sortComparator(sortMode));

  const collapsed = collapseByCluster(sorted);
  const visible = collapsed.slice(0, visibleCount);
  // Deux paliers distincts : d'abord révéler ce qui est déjà chargé (rendu
  // incrémental, aucun réseau), puis seulement demander la page suivante au
  // serveur (prop `hasMore`).
  const hasMoreLocal = visibleCount < collapsed.length;

  // Comptage par catégorie (avant filtre catégorie, après autres filtres).
  const preCatFiltered = events
    .filter(matchesSearch)
    .filter((e) => !activeTag || (e.tags?.includes(activeTag) ?? false))
    .filter((e) => {
      if (tab === "local") return e.lieu_lat !== null && e.lieu_lon !== null;
      if (tab === "national") return e.lieu_lat === null || e.lieu_lon === null;
      return true;
    });
  const eventCounts: Partial<Record<Categorie, number>> = {};
  for (const e of preCatFiltered) {
    eventCounts[e.categorie] = (eventCounts[e.categorie] ?? 0) + 1;
  }

  const toggleCategory = (cat: Categorie) => {
    setActiveCategories((prev) => {
      const next = new Set(prev);
      if (next.has(cat)) next.delete(cat);
      else next.add(cat);
      return next;
    });
  };

  const tabClass = (t: Tab) =>
    // whitespace-nowrap : vers 1100 px de large, « Tous (28) » se coupait
    // en deux lignes et la barre d'onglets doublait de hauteur.
    `px-2 py-1 text-xs rounded transition-colors whitespace-nowrap ${
      tab === t
        ? "bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 font-medium"
        : "text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700"
    }`;

  const hasActiveFilters = activeCategories.size > 0 || !!activeTag;

  return (
    // flex-1 + min-h-0 (et non h-full) : dans une colonne flex, h-full
    // demande 100 % de la hauteur du parent alors que des frères occupent
    // déjà de la place — la liste finissait écrasée.
    <div className="flex flex-col flex-1 min-h-0 overflow-hidden">
      {/* Alert banner */}
      <AlertBanner events={events} onSelect={onSelectEvent} />

      {/* Header + tabs */}
      <div className="px-4 pt-2 pb-1.5 md:pt-2.5 md:pb-2 border-b border-gray-200 dark:border-gray-700 shrink-0">
        <div className="flex items-center justify-between mb-1.5 md:mb-2">
          {/* Titre redondant sur mobile avec l'onglet « Actualités » actif */}
          <h2 className="hidden md:block text-sm font-semibold text-gray-700 dark:text-gray-200">Actualités</h2>
          <div className="flex items-center gap-1.5">
            {activeTag && (
              <button
                onClick={() => setActiveTag(null)}
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[var(--radius)] bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 text-xs font-medium hover:bg-blue-200 transition-colors"
              >
                #{activeTag}
                <svg className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            )}
            {collapsed.length > 0 && (
              <span className="text-xs text-gray-500 dark:text-gray-400">{collapsed.length}</span>
            )}
            <select
              value={sortMode}
              onChange={(e) => changeSortMode(e.target.value as SortMode)}
              aria-label="Ordre de tri du fil"
              className="text-[10px] px-1 py-0.5 rounded-[var(--radius)] border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/40 text-gray-600 dark:text-gray-300 focus:outline-hidden focus:border-blue-400 cursor-pointer"
              title="Ordre de tri du fil"
            >
              {SORT_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
            <button
              onClick={() => {
                const next = !compactMode;
                setCompactMode(next);
                ecrireStockage("faire-info-compact", next ? "1" : "0");
              }}
              // Interrupteur : libellé fixe, état porté par aria-pressed (un
              // libellé qui change ET un état se contredisaient à l'oral).
              aria-pressed={compactMode}
              title={compactMode ? "Revenir à la vue détaillée" : "Passer en vue compacte"}
              className={`text-[10px] px-1 py-0.5 rounded-[var(--radius)] border cursor-pointer transition-colors ${
                compactMode
                  ? "border-blue-300 dark:border-blue-700 bg-blue-50 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300"
                  : "border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/40 text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700/60"
              }`}
            >
              <span className="inline-flex items-center gap-1">
                <svg className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24" aria-hidden="true">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M4 7h16M4 12h16M4 17h16" />
                </svg>
                Compact
              </span>
            </button>
          </div>
        </div>
        <div className="relative mb-1.5 md:mb-2">
          <svg className="absolute left-2 top-1/2 -translate-y-1/2 w-3 h-3 text-gray-500 dark:text-gray-400 pointer-events-none" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
          </svg>
          <input
            ref={searchInputRef}
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onFocus={() => { if (suggestions.length > 0) setShowSuggestions(true); }}
            onBlur={() => setShowSuggestions(false)}
            onKeyDown={(e) => {
              // Combobox ARIA : le focus reste dans le champ, les flèches
              // parcourent la liste, Entrée choisit, Échap ferme la liste
              // (sans effacer la recherche, ce que fait Échap liste fermée).
              if (e.key === "ArrowDown" && suggestions.length > 0) {
                e.preventDefault();
                setShowSuggestions(true);
                setSuggestionActive((i) => (i + 1) % suggestions.length);
              } else if (e.key === "ArrowUp" && listeOuverte) {
                e.preventDefault();
                setSuggestionActive((i) => (i <= 0 ? suggestions.length - 1 : i - 1));
              } else if (e.key === "Enter" && listeOuverte && suggestionActive >= 0) {
                e.preventDefault();
                choisirSuggestion(suggestions[suggestionActive].label);
              } else if (e.key === "Escape" && listeOuverte) {
                e.preventDefault();
                setShowSuggestions(false);
                setSuggestionActive(-1);
              }
            }}
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={listeOuverte}
            aria-controls="suggestions-recherche"
            aria-activedescendant={listeOuverte && suggestionActive >= 0 ? `suggestion-${suggestionActive}` : undefined}
            placeholder="Rechercher… (/)"
            className="w-full pl-6 pr-3 py-1 text-xs rounded-[var(--radius)] border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-900/40 focus:outline-hidden focus:border-blue-400 focus:bg-white dark:focus:bg-gray-800 transition-colors"
            aria-label="Rechercher dans les événements"
          />
          <ul
            id="suggestions-recherche"
            role="listbox"
            aria-label="Lieux suggérés"
            hidden={!listeOuverte}
            className="absolute z-20 left-0 right-0 mt-0.5 bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-[var(--radius)] shadow-lg text-xs max-h-48 overflow-y-auto"
          >
            {suggestions.map((s, i) => (
              <li
                key={`${s.type}-${s.label}`}
                id={`suggestion-${i}`}
                role="option"
                aria-selected={i === suggestionActive}
                // mousedown empêché : le champ garde le focus, la liste ne
                // se ferme donc pas (blur) avant que le clic n'aboutisse.
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => choisirSuggestion(s.label)}
                className={`px-3 py-1.5 cursor-pointer text-gray-700 dark:text-gray-200 flex items-center gap-2 ${
                  i === suggestionActive ? "bg-blue-50 dark:bg-blue-900/30" : "hover:bg-blue-50 dark:hover:bg-blue-900/30"
                }`}
              >
                <svg className="w-3 h-3 shrink-0 text-gray-400" fill="currentColor" viewBox="0 0 20 20" aria-hidden="true">
                  <path fillRule="evenodd" d="M5.05 4.05a7 7 0 119.9 9.9L10 18.9l-4.95-4.95a7 7 0 010-9.9zM10 11a2 2 0 100-4 2 2 0 000 4z" clipRule="evenodd" />
                </svg>
                <span className="flex-1 truncate">{s.label}</span>
                <span className="text-[10px] text-gray-500 dark:text-gray-400">{s.count}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="flex gap-1 items-center">
          <button className={tabClass("all")} aria-pressed={tab === "all"} onClick={() => setTab("all")}>
            Tous ({searchFiltered.length})
          </button>
          <button className={tabClass("local")} aria-pressed={tab === "local"} onClick={() => setTab("local")}>
            <span className="inline-flex items-center gap-0.5">
              <svg className="w-3 h-3" fill="currentColor" viewBox="0 0 20 20">
                <path fillRule="evenodd" d="M5.05 4.05a7 7 0 119.9 9.9L10 18.9l-4.95-4.95a7 7 0 010-9.9zM10 11a2 2 0 100-4 2 2 0 000 4z" clipRule="evenodd" />
              </svg>
              Carte ({localCount})
            </span>
          </button>
          <button className={tabClass("national")} aria-pressed={tab === "national"} onClick={() => setTab("national")}>
            National ({nationalCount})
          </button>
          <button
            onClick={() => setShowFilters((v) => !v)}
            className={`ml-auto px-2 py-1 text-xs rounded transition-colors flex items-center gap-1 ${
              showFilters || hasActiveFilters
                ? "bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300 font-medium"
                : "text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700"
            }`}
            title="Filtrer par catégorie"
          >
            <svg className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2a1 1 0 01-.293.707L13 13.414V19a1 1 0 01-.553.894l-4 2A1 1 0 017 21v-7.586L3.293 6.707A1 1 0 013 6V4z" />
            </svg>
            {hasActiveFilters ? `Filtres (${activeCategories.size + (activeTag ? 1 : 0)})` : "Filtrer"}
          </button>
        </div>
      </div>

      {/* Category filter bar (collapsible) */}
      {showFilters && (
        <CategoryFilterBar
          activeCategories={activeCategories}
          onToggle={toggleCategory}
          onClear={() => setActiveCategories(new Set())}
          eventCounts={eventCounts}
        />
      )}

      {/* List */}
      <div
        ref={listRef}
        className="flex-1 min-h-0 overflow-y-auto overscroll-contain relative"
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
      >
        {/* Indicateur de tirage (mobile) */}
        {pullDistance > 0 && (
          <div
            className="flex items-center justify-center text-[11px] text-gray-500 dark:text-gray-400 overflow-hidden transition-[height] duration-75"
            style={{ height: pullDistance }}
            aria-hidden="true"
          >
            {pullDistance >= PULL_TRIGGER_PX ? "↻ Relâchez pour actualiser" : "↓ Tirez pour actualiser"}
          </div>
        )}
        {error && !isLoading && sorted.length === 0 && (
          <div className="flex flex-col items-center justify-center h-40 gap-3 px-4">
            <svg className="w-8 h-8 text-red-400 shrink-0" fill="none" stroke="currentColor" strokeWidth={1.5} viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
            </svg>
            <div className="text-center">
              <p className="text-sm font-medium text-red-600 dark:text-red-400 mb-1">Serveur inaccessible</p>
              <p className="text-xs text-gray-500 dark:text-gray-400">Vérifiez que le backend est en ligne</p>
            </div>
            {onRetry && (
              <button
                onClick={onRetry}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-md border border-blue-300 dark:border-blue-700 text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-900/30 hover:bg-blue-100 dark:hover:bg-blue-900/40 transition-colors"
              >
                <svg className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                </svg>
                Réessayer
              </button>
            )}
          </div>
        )}

        {isLoading && sorted.length === 0 && (
          <div className="flex flex-col gap-3 p-4">
            {[...Array(5)].map((_, i) => (
              <div key={i} className="animate-pulse">
                <div className="h-3 bg-gray-200 dark:bg-gray-600 rounded-[var(--radius)] w-full mb-1.5" />
                <div className="h-3 bg-gray-200 dark:bg-gray-600 rounded-[var(--radius)] w-3/4 mb-2" />
                <div className="h-2 bg-gray-100 dark:bg-gray-700 rounded-[var(--radius)] w-1/2" />
              </div>
            ))}
          </div>
        )}

        {!isLoading && !error && sorted.length === 0 && (
          <div className="flex flex-col items-center justify-center h-32 text-sm text-gray-500 dark:text-gray-400 gap-1">
            {searchLower || hasActiveFilters ? (
              <>
                <span>Aucun résultat pour ces filtres</span>
                <button
                  onClick={() => { setSearch(""); setActiveCategories(new Set()); setActiveTag(null); }}
                  className="text-xs text-blue-500 hover:underline"
                >
                  Effacer les filtres
                </button>
              </>
            ) : (
              <span>Aucun événement</span>
            )}
          </div>
        )}

        {visible.map(({ event, duplicates }) => (
          <EventCard
            key={event.id}
            event={event}
            isLive={liveEventIds?.has(event.id) ?? false}
            selected={event.id === selectedEventId}
            onSelect={onSelectEvent}
            activeTag={activeTag}
            onTagClick={(tag) => setActiveTag(activeTag === tag ? null : tag)}
            compact={compactMode}
            duplicates={duplicates}
          />
        ))}

        {/* Charger plus — d'abord le stock local, puis le serveur */}
        {(hasMoreLocal || hasMore) && (
          <div className="px-4 py-3 border-t border-gray-100 dark:border-gray-700 text-center">
            {hasMoreLocal ? (
              <button
                onClick={() => setVisibleCount((v) => v + PAGE_SIZE)}
                className="text-xs text-blue-600 dark:text-blue-400 hover:text-blue-800 hover:underline"
              >
                Charger {Math.min(PAGE_SIZE, collapsed.length - visibleCount)} de plus
                <span className="text-gray-500 dark:text-gray-400 ml-1">({visibleCount} / {collapsed.length})</span>
              </button>
            ) : (
              <button
                onClick={onLoadMore}
                disabled={loadingMore}
                className="text-xs text-blue-600 dark:text-blue-400 hover:text-blue-800 hover:underline disabled:opacity-50 disabled:cursor-wait"
              >
                {loadingMore ? "Chargement…" : "Charger plus d'événements"}
                {totalAvailable > 0 && (
                  <span className="text-gray-500 dark:text-gray-400 ml-1">
                    ({events.length} / {totalAvailable})
                  </span>
                )}
              </button>
            )}
            {moreError && (
              <p className="mt-1 text-[10px] text-red-500">
                Chargement impossible — vérifiez la connexion, puis réessayez.
              </p>
            )}
          </div>
        )}

        {collapsed.length > 8 && !hasMoreLocal && !hasMore && (
          // Dans le coin, en pastille ronde : centré et accompagné de son
          // libellé, il recouvrait le résumé de la carte qui passait dessous.
          <div className="sticky bottom-2 flex justify-end pr-2 pb-2 pointer-events-none">
            <button
              onClick={() => listRef.current?.scrollTo({ top: 0, behavior: "smooth" })}
              aria-label="Revenir en haut du fil"
              title="Revenir en haut du fil"
              className="pointer-events-auto flex items-center justify-center w-8 h-8 bg-white/95 dark:bg-gray-800/95 border border-gray-200 dark:border-gray-700 shadow-md rounded-full text-gray-500 dark:text-gray-400 hover:text-blue-600 hover:border-blue-300 transition-colors"
            >
              <svg className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24" aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M5 15l7-7 7 7" />
              </svg>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

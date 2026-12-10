"use client";

import { useState } from "react";
import useSWR from "swr";
import { ALL_CATEGORIES, API_BASE_URL, CATEGORY_CONFIG, varsCategorie } from "@/lib/constants";
import { Categorie, EventFilters } from "@/lib/types";
import { urlFlux } from "@/lib/urlEtat";
import type { TrendItem } from "@/lib/api";
import { IconeCalendrier, IconeTendances } from "./Icones";

const DEFAULT_FILTERS: EventFilters = {
  categories: ALL_CATEGORIES,
  gravite_min: 0,
  depuis_heures: 48,
};

interface FilterBarProps {
  filters: EventFilters;
  onCategoriesChange: (categories: Categorie[]) => void;
  onGraviteChange: (gravite_min: number) => void;
  onDepuisHeuresChange: (heures: number) => void;
  onRefresh: () => void;
  onResetFilters?: () => void;
  isLoading: boolean;
  eventCounts?: Partial<Record<Categorie, number>>;
  /** Département sélectionné, repris dans le lien d'abonnement au flux. */
  selectedDept?: string | null;
}

const GRAVITE_OPTIONS: { value: number; label: string }[] = [
  { value: 0, label: "Informations" },
  { value: 1, label: "Vigilance+" },
  { value: 2, label: "Alerte+" },
  { value: 3, label: "Urgence" },
];

const DEPUIS_OPTIONS: { value: number; label: string }[] = [
  { value: 24, label: "24h" },
  { value: 48, label: "48h" },
  { value: 168, label: "7j" },
  { value: 720, label: "30j" },
];

export default function FilterBar({
  filters,
  onCategoriesChange,
  onGraviteChange,
  onDepuisHeuresChange,
  onRefresh,
  onResetFilters,
  isLoading,
  eventCounts,
  selectedDept,
}: FilterBarProps) {
  // Feature 3: custom date range
  const [showDateRange, setShowDateRange] = useState(false);
  const [dateFrom, setDateFrom] = useState("");
  // Sur mobile, les ~20 boutons de filtres dévorent l'écran : repliés par
  // défaut derrière un bouton « Filtres » avec badge des filtres actifs.
  const [mobileOpen, setMobileOpen] = useState(false);

  const { data: trendsData } = useSWR(
    "trends",
    () => fetch(`${API_BASE_URL}/trends`).then((r) => r.json() as Promise<{ trends: TrendItem[] }>),
    { refreshInterval: 5 * 60 * 1000, revalidateOnFocus: false }
  );
  const trendingCats = new Set<string>((trendsData?.trends ?? []).map((t) => t.categorie));

  function toggleCategory(cat: Categorie) {
    if (filters.categories.includes(cat)) {
      if (filters.categories.length === 1) return;
      onCategoriesChange(filters.categories.filter((c) => c !== cat));
    } else {
      onCategoriesChange([...filters.categories, cat]);
    }
  }

  function selectAllCategories() {
    onCategoriesChange([...ALL_CATEGORIES]);
  }

  // When user picks a "from" date, convert to hours-ago and update filter
  const handleDateFrom = (value: string) => {
    setDateFrom(value);
    if (value) {
      const hoursAgo = Math.ceil((Date.now() - new Date(value).getTime()) / 3_600_000);
      onDepuisHeuresChange(Math.max(1, hoursAgo));
    }
  };

  const allSelected = filters.categories.length === ALL_CATEGORIES.length;
  const isDefault =
    allSelected &&
    filters.gravite_min === DEFAULT_FILTERS.gravite_min &&
    filters.depuis_heures === DEFAULT_FILTERS.depuis_heures;

  // Check if current depuis_heures matches one of the presets
  const matchesPreset = DEPUIS_OPTIONS.some((o) => o.value === filters.depuis_heures);

  // Nombre de familles de filtres écartées du défaut (badge du bouton mobile).
  const activeFilterCount =
    (allSelected ? 0 : 1) +
    (filters.gravite_min > 0 ? 1 : 0) +
    (filters.depuis_heures !== DEFAULT_FILTERS.depuis_heures ? 1 : 0);

  return (
    <div className="flex items-center gap-3 flex-wrap flex-1 min-w-0">
      {/* Bouton mobile : déplie/replie les filtres */}
      <button
        onClick={() => setMobileOpen((v) => !v)}
        aria-expanded={mobileOpen}
        aria-label="Afficher ou masquer les filtres"
        className="md:hidden flex items-center gap-1.5 text-xs px-2.5 py-1.5 btn-filtre border border-gray-300 dark:border-gray-600 text-gray-600 dark:text-gray-300 bg-white dark:bg-gray-800 hover:bg-gray-50 dark:hover:bg-gray-700/50"
      >
        <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2a1 1 0 01-.293.707L13 13.414V19a1 1 0 01-.553.894l-4 2A1 1 0 017 21v-7.586L3.293 6.707A1 1 0 013 6V4z" />
        </svg>
        Filtres
        {activeFilterCount > 0 && (
          <span className="inline-flex items-center justify-center w-4 h-4 rounded-full bg-blue-600 text-white text-[10px] font-bold">
            {activeFilterCount}
          </span>
        )}
        <span aria-hidden="true" className="text-gray-500 dark:text-gray-400">{mobileOpen ? "▲" : "▼"}</span>
      </button>

      {/* Contenu des filtres : toujours visible en desktop, repliable en mobile */}
      <div className={`${mobileOpen ? "flex" : "hidden"} md:flex items-center gap-3 flex-wrap flex-1 min-w-0 w-full md:w-auto`}>
      {/* Categories */}
      <div className="flex items-center gap-1 flex-wrap">
        <button
          onClick={selectAllCategories}
          className={`text-xs px-2.5 py-1.5 md:px-2 md:py-1 btn-filtre border ${
            allSelected
              ? "bg-gray-700 dark:bg-gray-600 text-white border-gray-700 dark:border-gray-500"
              : "bg-white dark:bg-gray-800 text-gray-600 dark:text-gray-300 border-gray-300 dark:border-gray-600 hover:border-gray-500"
          }`}
          title="Toutes les catégories"
        >
          Tout
        </button>

        {ALL_CATEGORIES.map((cat) => {
          const config = CATEGORY_CONFIG[cat];
          const active = filters.categories.includes(cat);
          return (
            // Teinte légère quand la catégorie est affichée, neutre et icône
            // éteinte quand elle est masquée : l'état se lit d'un coup d'œil,
            // là où seize fonds saturés ne laissaient rien ressortir.
            <button
              key={cat}
              onClick={() => toggleCategory(cat)}
              aria-pressed={active}
              title={trendingCats.has(cat) ? `${config.label} — en hausse` : config.label}
              data-cat={cat}
              className={`relative text-xs px-2.5 py-1.5 md:px-2 md:py-1 btn-filtre border flex items-center gap-1 ${
                active
                  ? "cat-teinte text-gray-800 dark:text-gray-100 font-medium hover:brightness-95 dark:hover:brightness-125"
                  : "bg-white dark:bg-gray-800 text-gray-500 dark:text-gray-400 border-gray-200 dark:border-gray-700 hover:border-gray-400"
              }`}
              style={varsCategorie(cat)}
            >
              <span className={active ? "" : "grayscale opacity-50"} aria-hidden="true">{config.icon}</span>
              {/* Libellé lu par les lecteurs d'écran à toutes les largeurs —
                  l'icône seule ne nommait pas le bouton —, affiché dès lg. */}
              <span className="sr-only lg:not-sr-only">{config.label}</span>
              {eventCounts?.[cat] !== undefined && eventCounts[cat]! > 0 && (
                <span className="text-[10px] font-semibold text-gray-500 dark:text-gray-400">
                  {eventCounts[cat]}
                </span>
              )}
              {trendingCats.has(cat) && (
                <span
                  className="absolute -top-1.5 -right-1.5 flex items-center justify-center w-3.5 h-3.5 rounded-full bg-orange-500 text-white ring-2 ring-white dark:ring-gray-800"
                  aria-label="En hausse"
                >
                  <IconeTendances className="w-2.5 h-2.5" />
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Gravite filter */}
      <div className="flex items-center gap-1">
        <span className="text-xs text-gray-500 dark:text-gray-400 hidden sm:inline">Gravité :</span>
        {GRAVITE_OPTIONS.map((opt) => (
          <button
            key={opt.value}
            onClick={() => onGraviteChange(opt.value)}
            className={`text-xs px-2.5 py-1.5 md:px-2 md:py-1 btn-filtre border ${
              filters.gravite_min === opt.value
                ? "bg-gray-700 dark:bg-gray-600 text-white border-gray-700 dark:border-gray-500"
                : "bg-white dark:bg-gray-800 text-gray-600 dark:text-gray-300 border-gray-300 dark:border-gray-600 hover:border-gray-500"
            }`}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {/* Période */}
      <div className="flex items-center gap-1 flex-wrap">
        <span className="text-xs text-gray-500 dark:text-gray-400 hidden md:inline">Période :</span>
        {DEPUIS_OPTIONS.map((opt) => (
          <button
            key={opt.value}
            onClick={() => {
              onDepuisHeuresChange(opt.value);
              setShowDateRange(false);
              setDateFrom("");
            }}
            className={`text-xs px-2.5 py-1.5 md:px-2 md:py-1 rounded border transition-colors ${
              filters.depuis_heures === opt.value && !showDateRange
                ? "bg-gray-700 dark:bg-gray-600 text-white border-gray-700 dark:border-gray-500"
                : "bg-white dark:bg-gray-800 text-gray-600 dark:text-gray-300 border-gray-300 dark:border-gray-600 hover:border-gray-500"
            }`}
          >
            {opt.label}
          </button>
        ))}

        {/* Feature 3: Intervalle toggle */}
        <button
          onClick={() => {
            setShowDateRange((v) => {
              if (v) {
                // closing — reset date
                setDateFrom("");
              }
              return !v;
            });
          }}
          className={`px-2.5 py-1.5 md:px-2 md:py-1 rounded text-xs border transition-colors ${
            showDateRange
              ? "bg-indigo-600 text-white border-indigo-700"
              : "bg-white dark:bg-gray-800 text-gray-600 dark:text-gray-300 border-gray-200 dark:border-gray-700 hover:border-indigo-400"
          }`}
          title="Intervalle personnalisé"
          aria-label="Intervalle personnalisé"
          aria-pressed={showDateRange}
        >
          <IconeCalendrier className="w-4 h-4 block" />
        </button>

        {/* Feature 3: Date range inputs */}
        {showDateRange && (
          <div className="flex items-center gap-1 flex-wrap">
            <label className="text-[10px] text-gray-500 dark:text-gray-400 hidden sm:inline">Depuis&nbsp;:</label>
            <input
              type="datetime-local"
              value={dateFrom}
              onChange={(e) => handleDateFrom(e.target.value)}
              className="text-[10px] px-1.5 py-1 border border-gray-300 dark:border-gray-600 rounded-[var(--radius)] text-gray-700 dark:text-gray-200 bg-white dark:bg-gray-800 hover:border-indigo-400 focus:outline-hidden focus:border-indigo-500 transition-colors"
              title="Début de la période"
            />
            {dateFrom && !matchesPreset && (
              <span className="text-[10px] text-indigo-600 dark:text-indigo-300 font-medium whitespace-nowrap">
                soit {filters.depuis_heures >= 168
                  ? `${Math.round(filters.depuis_heures / 24)} j`
                  : `${filters.depuis_heures} h`}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Reset filters */}
      {!isDefault && onResetFilters && (
        <button
          onClick={() => {
            onResetFilters();
            setShowDateRange(false);
            setDateFrom("");
          }}
          className="flex items-center gap-1 text-xs px-2.5 py-1.5 md:px-2 md:py-1 rounded-[var(--radius)] border border-gray-300 dark:border-gray-600 text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
          title="Réinitialiser tous les filtres"
        >
          <svg className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
          </svg>
          <span className="hidden sm:inline">Réinit.</span>
        </button>
      )}

      {/* Abonnement au flux, reprenant les filtres affichés. Le flux savait
          déjà filtrer par catégorie, gravité et département, mais rien ne
          l'offrait dans l'interface : la fonctionnalité la plus complète du
          projet était aussi la seule sans point d'entrée. */}
      <a
        href={urlFlux(API_BASE_URL, { filters, dept: selectedDept ?? null })}
        target="_blank"
        rel="noopener noreferrer"
        className="flex items-center gap-1 text-xs px-2.5 py-1.5 md:px-2 md:py-1 rounded-[var(--radius)] border border-orange-300 dark:border-orange-700 text-orange-700 dark:text-orange-300 hover:bg-orange-50 dark:hover:bg-orange-900/30 transition-colors ml-auto"
        title="S'abonner en RSS aux événements correspondant aux filtres affichés"
      >
        <svg className="w-3 h-3" fill="currentColor" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M6.18 15.64a2.18 2.18 0 012.18 2.18C8.36 19 7.38 20 6.18 20 5 20 4 19 4 17.82a2.18 2.18 0 012.18-2.18zM4 4.44A15.56 15.56 0 0119.56 20h-2.83A12.73 12.73 0 004 7.27V4.44zm0 5.66a9.9 9.9 0 019.9 9.9h-2.83A7.07 7.07 0 004 12.93V10.1z" />
        </svg>
        <span className="hidden sm:inline">S&apos;abonner</span>
      </a>

      {/* Refresh */}
      <button
        onClick={onRefresh}
        disabled={isLoading}
        // `ml-auto` retiré : il est désormais porté par le lien d'abonnement,
        // qui ouvre le groupe de droite. Deux `ml-auto` dans la même rangée
        // auraient réparti l'espace ENTRE les deux boutons au lieu de les
        // regrouper.
        className="flex items-center gap-1 text-xs px-3 py-1 rounded-[var(--radius)] border border-blue-300 dark:border-blue-700 text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-900/30 hover:bg-blue-100 dark:hover:bg-blue-900/40 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
        // « Actualiser les données » laissait croire que le bouton relançait
        // la collecte. Il ne fait que relire la base : si la dernière collecte
        // date de midi, il redonnera exactement les mêmes événements.
        title="Recharger depuis le serveur — ne relance pas la collecte des sources"
      >
        <svg
          className={`w-3 h-3 ${isLoading ? "animate-spin" : ""}`}
          fill="none"
          stroke="currentColor"
          strokeWidth={2.5}
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
          />
        </svg>
        <span className="hidden sm:inline">Actualiser</span>
      </button>
      </div>
    </div>
  );
}

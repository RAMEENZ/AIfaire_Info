"use client";

import { parseISO, format, formatDistanceToNow } from "date-fns";
import { fr } from "date-fns/locale";

import { CATEGORY_CONFIG, varsCategorie } from "@/lib/constants";
import { Categorie, Event } from "@/lib/types";

interface StatsBarProps {
  localCount: number;
  nationalCount: number;
  newestEventDate: string | null;
  events: Event[];
  activeCategoryFilter?: Categorie | null;
  onCategorySelect?: (cat: Categorie) => void;
}

function formatNewestDate(iso: string | null): string {
  if (!iso) return "";
  try {
    const d = parseISO(iso);
    const diffMs = Date.now() - d.getTime();
    if (diffMs < 60_000) return "à l'instant";
    if (diffMs < 86_400_000) return formatDistanceToNow(d, { locale: fr, addSuffix: true });
    return format(d, "d MMM", { locale: fr });
  } catch {
    return "";
  }
}

export default function StatsBar({ localCount, nationalCount, newestEventDate, events, activeCategoryFilter, onCategorySelect }: StatsBarProps) {
  const time = formatNewestDate(newestEventDate);
  const total = localCount + nationalCount;

  const catCounts: Partial<Record<Categorie, number>> = {};
  for (const e of events) {
    catCounts[e.categorie] = (catCounts[e.categorie] ?? 0) + 1;
  }
  const activeCats = (Object.entries(catCounts) as [Categorie, number][]).sort((a, b) => b[1] - a[1]);

  return (
    <div className="px-4 py-1.5 bg-gray-50 dark:bg-gray-900/40 border-b border-gray-200 dark:border-gray-700 shrink-0">
      {/* Une seule ligne, jamais coupée : dans une colonne de 360 px, le
          retour à la ligne scindait « 25 / localisés » et « Dernier article à
          / l'instant ». La fraîcheur, à droite, s'abrège en dernier. */}
      <div className="flex items-center gap-1.5 text-xs whitespace-nowrap min-w-0">
        <span>
          <span className="font-semibold text-gray-700 dark:text-gray-200">{total}</span>{" "}
          <span className="text-gray-500 dark:text-gray-400">événement{total !== 1 ? "s" : ""}</span>
        </span>

        <span className="text-gray-300 dark:text-gray-600" aria-hidden="true">·</span>

        <span className="inline-flex items-center gap-1 text-blue-600 dark:text-blue-400 font-medium">
          <svg className="w-3 h-3" fill="currentColor" viewBox="0 0 20 20">
            <path fillRule="evenodd" d="M5.05 4.05a7 7 0 119.9 9.9L10 18.9l-4.95-4.95a7 7 0 010-9.9zM10 11a2 2 0 100-4 2 2 0 000 4z" clipRule="evenodd" />
          </svg>
          {localCount} localisé{localCount !== 1 ? "s" : ""}
        </span>

        <span className="text-gray-500 dark:text-gray-400">
          {/* « national » fait « nationaux » : le pluriel remplace la
              terminaison, il ne s'y ajoute pas. Accoler « aux » donnait
              « nationalaux », visible dans le bandeau de statistiques. */}
          · {nationalCount} {nationalCount !== 1 ? "nationaux" : "national"}
        </span>

        {time && (
          <span className="ml-auto pl-2 min-w-0 truncate text-gray-500 dark:text-gray-400" title={`Dernier article reçu ${time}`}>
            Dernier article {time}
          </span>
        )}
      </div>

      {activeCats.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-1.5">
          {activeCats.map(([cat, count]) => {
            const cfg = CATEGORY_CONFIG[cat];
            if (!cfg) return null;
            const isActive = activeCategoryFilter === cat;
            return (
              // Raccourci « cette catégorie seulement » : même teinte que les
              // pastilles de filtre, pour ne pas refaire un second arc-en-ciel.
              <button
                key={cat}
                onClick={() => onCategorySelect?.(cat)}
                data-cat={cat}
                aria-pressed={isActive}
                aria-label={`${cfg.label} : ${count}`}
                className={`cat-teinte inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-medium text-gray-700 dark:text-gray-200 transition ${
                  onCategorySelect ? "cursor-pointer hover:brightness-95 dark:hover:brightness-125" : "cursor-default"
                } ${isActive ? "ring-2 ring-blue-500 ring-offset-1 dark:ring-offset-gray-800" : ""}`}
                style={varsCategorie(cat)}
                title={isActive ? `Afficher toutes les catégories` : `${cfg.label} seulement`}
              >
                <span aria-hidden="true">{cfg.icon}</span> {count}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

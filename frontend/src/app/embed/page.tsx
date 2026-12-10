"use client";

import { useEffect, useState, Suspense } from "react";
import dynamic from "next/dynamic";
import { useSearchParams } from "next/navigation";

import { API_BASE_URL } from "@/lib/constants";
import type { Event } from "@/lib/types";
import Wordmark from "@/components/Wordmark";

const MapWrapper = dynamic(() => import("@/components/MapWrapper"), {
  ssr: false,
  loading: () => (
    <div className="flex-1 flex items-center justify-center bg-gray-100">
      <span className="text-gray-400 text-sm">Chargement…</span>
    </div>
  ),
});

function EmbedContent() {
  const params = useSearchParams();
  const dept = params.get("dept");
  const catsParam = params.get("categories");
  const [events, setEvents] = useState<Event[]>([]);
  const [selected, setSelected] = useState<Event | null>(null);

  useEffect(() => {
    const search = new URLSearchParams();
    search.set("depuis", new Date(Date.now() - 48 * 3600_000).toISOString());
    if (dept) search.set("dept", dept);
    if (catsParam) catsParam.split(",").filter(Boolean).forEach((c) => search.append("categories", c));
    fetch(`${API_BASE_URL}/events/map?${search}`)
      .then((r) => r.json())
      .then((data) => setEvents(data.events ?? []))
      .catch(() => {});
  }, [dept, catsParam]);

  return (
    <div className="h-screen w-screen flex flex-col bg-white dark:bg-gray-900">
      <div className="flex-1 min-h-0">
        <MapWrapper
          events={events}
          selectedEvent={selected}
          onSelectEvent={setSelected}
        />
      </div>
      {/* Bandeau sous la carte, et non par-dessus : la signature posée en
          absolu chevauchait l'attribution OpenStreetMap / IGN (obligatoire)
          dans le coin inférieur droit. */}
      <div className="flex items-center gap-3 border-t border-gray-200 dark:border-gray-700 px-3 py-1.5 text-xs bg-white dark:bg-gray-800 min-h-8">
        {selected ? (
          <a
            href={selected.source_url}
            target="_blank"
            rel="noopener noreferrer"
            className="flex-1 min-w-0 truncate font-medium text-gray-900 dark:text-gray-100 hover:text-blue-700 dark:hover:text-blue-400"
          >
            {selected.titre}
          </a>
        ) : (
          <span className="flex-1 min-w-0 truncate text-gray-500 dark:text-gray-400">
            {events.length > 0
              ? "Touchez un marqueur pour afficher l'événement."
              : "Actualité géolocalisée des dernières 48 h."}
          </span>
        )}
        <a
          href="/"
          target="_blank"
          rel="noopener noreferrer"
          className="shrink-0 inline-flex items-center gap-1 text-gray-500 dark:text-gray-400 hover:text-blue-600 dark:hover:text-blue-400"
          aria-label="(ai)Faire Info — ouvrir le site dans un nouvel onglet"
        >
          <Wordmark taille="sm" />
          <span aria-hidden="true">↗</span>
        </a>
      </div>
    </div>
  );
}

export default function EmbedPage() {
  return (
    <Suspense fallback={<div className="h-screen flex items-center justify-center text-gray-400">Chargement…</div>}>
      <EmbedContent />
    </Suspense>
  );
}

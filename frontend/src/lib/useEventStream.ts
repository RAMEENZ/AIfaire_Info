"use client";

import { useEffect, useRef, useState } from "react";

import { API_BASE_URL } from "./constants";
import { Categorie, Event } from "./types";

/**
 * Flux temps réel (SSE, `/events/stream`) : événements arrivés depuis
 * l'ouverture de la page, sans doublon, 200 au plus. Se reconnecte quand les
 * filtres changent ; `isLive` reflète l'état de la connexion.
 */
export function useEventStream(categories: Categorie[], graviteMin: number) {
  const [liveEvents, setLiveEvents] = useState<Event[]>([]);
  const [isLive, setIsLive] = useState(false);
  const seenRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    const params = new URLSearchParams();
    categories.forEach((c) => params.append("categories", c));
    if (graviteMin > 0) params.set("gravite_min", String(graviteMin));

    const es = new EventSource(`${API_BASE_URL}/events/stream?${params}`);

    es.addEventListener("connected", () => setIsLive(true));

    es.addEventListener("events", (e: MessageEvent) => {
      try {
        const incoming: Event[] = JSON.parse(e.data);
        const fresh = incoming.filter((ev) => !seenRef.current.has(ev.id));
        if (fresh.length > 0) {
          fresh.forEach((ev) => seenRef.current.add(ev.id));
          setLiveEvents((prev) => [...fresh, ...prev].slice(0, 200));
        }
      } catch {
        // ignore parse errors
      }
    });

    es.onerror = () => setIsLive(false);

    return () => {
      es.close();
      setIsLive(false);
    };
  // Reconnect only when filters change
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [categories.join(","), graviteMin]);

  return { liveEvents, isLive };
}

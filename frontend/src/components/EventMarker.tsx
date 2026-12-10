"use client";

import { useCallback, useMemo, useState } from "react";
import { Marker, Popup } from "react-leaflet";
import { format, parseISO } from "date-fns";
import { fr } from "date-fns/locale";
import type { DivIcon } from "leaflet";

import { fetchEventDetail } from "@/lib/api";
import { CATEGORY_CONFIG, GRAVITE_CONFIG, SOURCE_LABELS, readableTextColor, varsCategorie } from "@/lib/constants";
import { Event } from "@/lib/types";

const GRAVITE_COLORS: Record<number, string> = {
  0: "#6B7280",
  1: "#F59E0B",
  2: "#F97316",
  3: "#EF4444",
};

function graviteColor(gravite: number): string {
  return GRAVITE_COLORS[gravite] ?? "#6B7280";
}

function createMarkerIcon(event: Event, isSelected?: boolean): DivIcon | null {
  if (typeof window === "undefined") return null;
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const L = require("leaflet") as typeof import("leaflet");

  // Le fond dit la gravité, l'icône la catégorie. L'icône remplace une lettre
  // (« Po », « Cu », « Éc »…) que seule la légende permettait de décoder, et
  // qui confondait Pollution et Politique, Crue, Culture et Cyber.
  const color = graviteColor(event.gravite);
  const cfg = CATEGORY_CONFIG[event.categorie];
  const icone = cfg?.icon ?? "•";
  const titre = `${cfg?.label ?? event.categorie} — ${GRAVITE_CONFIG[event.gravite]?.label ?? ""}`;
  const size = event.gravite >= 2 ? 28 : 22;
  const extraClass = isSelected ? " faire-marker--selected" : "";

  return L.divIcon({
    className: "",
    // Nom accessible porté par le contenu, pas par un second bouton : Leaflet
    // rend DÉJÀ l'élément du marqueur focalisable (tabIndex 0, role="button",
    // option `keyboard`). Un role/tabindex de plus ici imbriquait deux boutons
    // et doublait chaque arrêt de tabulation. Le bouton de Leaflet tire son
    // nom de ce contenu, donc de cet aria-label.
    html: `<div class="faire-marker${extraClass}" title="${escapeAttr(titre)}" aria-label="${escapeAttr(event.titre)} — ${escapeAttr(titre)}" style="width:${size}px;height:${size}px;background:${color};font-size:${size <= 22 ? 11 : 14}px;--m:${color};">${icone}</div>`,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    popupAnchor: [0, -(size / 2 + 4)],
  });
}

function escapeAttr(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function formatDate(iso: string): string {
  try {
    return format(parseISO(iso), "d MMM yyyy 'à' HH:mm", { locale: fr });
  } catch {
    return iso;
  }
}

interface EventMarkerProps {
  event: Event;
  isSelected?: boolean;
  onSelect?: (event: Event) => void;
}

export default function EventMarker({ event, isSelected, onSelect }: EventMarkerProps) {
  const icon = useMemo(
    () => createMarkerIcon(event, isSelected),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [event.gravite, event.categorie, event.titre, isSelected]
  );

  // Les marqueurs viennent de /events/map, qui omet le résumé et les tags pour
  // alléger la charge utile. Sans complément, la bulle se réduisait à un titre
  // que l'utilisateur venait déjà de lire sur la carte — le clic ne rapportait
  // rien, sauf pour les vigilances météo dont le titre porte toute l'info.
  const [detail, setDetail] = useState<Event | null>(null);
  const [chargement, setChargement] = useState(false);
  const [echec, setEchec] = useState(false);

  const complet = detail ?? event;
  const detailManquant = event.resume_ia === null && detail === null;

  const chargerDetail = useCallback(() => {
    if (!detailManquant || chargement) return;
    setChargement(true);
    setEchec(false);
    fetchEventDetail(event.id)
      .then(setDetail)
      .catch(() => setEchec(true))
      .finally(() => setChargement(false));
  }, [detailManquant, chargement, event.id]);

  if (event.lieu_lat === null || event.lieu_lon === null) return null;
  if (!icon) return null;

  const catConfig = CATEGORY_CONFIG[complet.categorie];
  const graviteConfig = GRAVITE_CONFIG[complet.gravite] ?? GRAVITE_CONFIG[0];
  const sourceLabel =
    complet.source === "presse_rss" && complet.auteur
      ? complet.auteur
      : SOURCE_LABELS[complet.source] ?? complet.source;

  return (
    <Marker
      position={[event.lieu_lat, event.lieu_lon]}
      icon={icon}
      eventHandlers={{
        click: () => onSelect?.(event),
        // La fiche n'est demandée qu'à l'ouverture de la bulle : charger les
        // résumés des centaines de marqueurs affichés reviendrait à annuler
        // l'allègement de /events/map.
        popupopen: chargerDetail,
      }}
    >
      <Popup minWidth={280} maxWidth={300}>
        <div className="text-sm font-sans">
          {/* Header */}
          <div className="px-3 pt-3 pb-2">
            <a
              href={event.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="font-semibold text-gray-900 dark:text-gray-100 hover:text-blue-700 leading-snug block"
            >
              {complet.titre}
            </a>
          </div>

          {/* Badges */}
          <div className="px-3 pb-2 flex flex-wrap gap-1">
            <span
              data-cat={complet.categorie}
              className="cat-plein inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium"
              style={varsCategorie(complet.categorie)}
            >
              {catConfig?.icon} {catConfig?.label ?? event.categorie}
            </span>
            <span
              className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium"
              // Texte calculé, comme dans le fil : du blanc sur l'ambre de
              // « Vigilance » ne tenait que 2,1:1.
              style={{ backgroundColor: graviteConfig.color, color: readableTextColor(graviteConfig.color) }}
            >
              {graviteConfig.label}
            </span>
            {complet.lieu_nom && (
              <span className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-900/30 text-blue-700 dark:text-blue-300 text-xs">
                <svg className="w-3 h-3 shrink-0" fill="currentColor" viewBox="0 0 20 20" aria-hidden="true">
                  <path fillRule="evenodd" d="M5.05 4.05a7 7 0 119.9 9.9L10 18.9l-4.95-4.95a7 7 0 010-9.9zM10 11a2 2 0 100-4 2 2 0 000 4z" clipRule="evenodd" />
                </svg>
                {complet.lieu_nom}
              </span>
            )}
          </div>

          {/* Résumé IA — complété à l'ouverture pour les marqueurs de la carte */}
          {complet.resume_ia ? (
            <div className="px-3 pb-2">
              <p className="text-gray-700 dark:text-gray-200 leading-snug">{complet.resume_ia}</p>
              <span className="text-xs text-gray-500 dark:text-gray-400 italic mt-0.5 block">résumé automatique</span>
            </div>
          ) : chargement ? (
            <div className="px-3 pb-2" aria-live="polite">
              <div className="h-3 rounded-[var(--radius)] bg-gray-200 dark:bg-gray-700 animate-pulse mb-1.5" />
              <div className="h-3 w-3/4 rounded-[var(--radius)] bg-gray-200 dark:bg-gray-700 animate-pulse" />
              <span className="sr-only">Chargement du résumé…</span>
            </div>
          ) : echec ? (
            <div className="px-3 pb-2">
              <p className="text-xs text-gray-500 dark:text-gray-400">
                Résumé indisponible.{" "}
                <button
                  type="button"
                  onClick={chargerDetail}
                  className="underline hover:text-blue-700 dark:hover:text-blue-300"
                >
                  Réessayer
                </button>
              </p>
            </div>
          ) : null}

          {/* Tags */}
          {complet.tags && complet.tags.length > 0 && (
            <div className="px-3 pb-2 flex flex-wrap gap-1">
              {complet.tags.map((tag) => (
                <span
                  key={tag}
                  className="px-1.5 py-0.5 rounded-[var(--radius)] bg-gray-100 dark:bg-gray-700 text-gray-500 dark:text-gray-400 text-xs"
                >
                  #{tag}
                </span>
              ))}
            </div>
          )}

          {/* Footer */}
          <div className="px-3 pb-3 border-t border-gray-100 dark:border-gray-700 pt-2 flex justify-between text-xs text-gray-500 dark:text-gray-400">
            <span>{sourceLabel}</span>
            <span>{formatDate(complet.date_publication)}</span>
          </div>
        </div>
      </Popup>
    </Marker>
  );
}

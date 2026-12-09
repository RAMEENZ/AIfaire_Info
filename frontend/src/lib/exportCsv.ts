import { csvSafe } from "./constants";
import { Event } from "./types";

const COLONNES = [
  "id", "titre", "source", "auteur", "categorie", "gravite", "lieu_nom", "lieu_niveau",
  "lieu_lat", "lieu_lon", "date_publication", "source_url", "resume_ia",
] as const;

/**
 * Événements → texte CSV (séparateur virgule, en-tête en première ligne).
 *
 * Fonction pure, séparée du téléchargement pour être testée : c'est ici que
 * vivent les deux protections — guillemets doublés, et neutralisation des
 * formules (`csvSafe`) qu'un tableur exécuterait à l'ouverture d'un titre
 * commençant par « = ».
 */
export function evenementsEnCSV(events: Event[]): string {
  const esc = (v: string | null | undefined) => `"${csvSafe(v ?? "").replace(/"/g, '""')}"`;
  const rows = events.map((e) => [
    e.id, esc(e.titre), esc(e.source), esc(e.auteur), esc(e.categorie),
    e.gravite, esc(e.lieu_nom), esc(e.lieu_niveau),
    e.lieu_lat ?? "", e.lieu_lon ?? "",
    e.date_publication, esc(e.source_url), esc(e.resume_ia),
  ]);
  return [COLONNES.join(","), ...rows.map((r) => r.join(","))].join("\n");
}

/** Télécharge les événements en CSV (BOM UTF-8 : accents lisibles sous Excel). */
export function exporterCSV(events: Event[]): void {
  const blob = new Blob(["\uFEFF" + evenementsEnCSV(events)], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `faire-info-${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

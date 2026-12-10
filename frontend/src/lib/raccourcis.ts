import { lireStockage, ecrireStockage } from "./stockage";

/**
 * Raccourcis à une seule touche (/, ?, t, s, d, e, f) : désactivables.
 *
 * WCAG 2.1.4 (niveau A) exige de pouvoir couper un raccourci fait d'un seul
 * caractère : la commande vocale (« dicter "tendances" » tape un t…) et
 * certains lecteurs d'écran en mode formulaire les déclenchent par mégarde.
 * Les flèches et Échap ne sont pas concernées (ce ne sont pas des caractères).
 *
 * Lu à chaque frappe plutôt que mis en état React : les trois écouteurs
 * (page, fil, aide) voient la même valeur sans contexte partagé.
 */
const CLE = "faire-info-raccourcis";

export function raccourcisActifs(): boolean {
  return lireStockage(CLE) !== "0";
}

export function definirRaccourcisActifs(actifs: boolean): void {
  ecrireStockage(CLE, actifs ? "1" : "0");
}

/** Vrai si la frappe vise un champ de saisie : un raccourci n'y a pas cours. */
export function frappeDansUnChamp(): boolean {
  const el = typeof document !== "undefined" ? document.activeElement : null;
  if (!el) return false;
  return (
    el.tagName === "INPUT" ||
    el.tagName === "TEXTAREA" ||
    el.tagName === "SELECT" ||
    (el as HTMLElement).isContentEditable === true
  );
}

/**
 * Liste unique des raccourcis, affichée par l'aide « ? » et par la page
 * À propos (qui en tenait une copie, déjà désynchronisée).
 */
export const RACCOURCIS: { touches: string; action: string }[] = [
  { touches: "/", action: "Rechercher dans le fil" },
  { touches: "↑ / ↓", action: "Naviguer entre les événements" },
  { touches: "Échap", action: "Effacer la recherche / fermer" },
  { touches: "t", action: "Aller aux tendances" },
  { touches: "s", action: "Aller aux statistiques" },
  { touches: "d", action: "Effacer le département sélectionné" },
  { touches: "e", action: "Copier le code d'intégration (iframe)" },
  { touches: "f", action: "Aller aux favoris" },
  { touches: "?", action: "Afficher l'aide des raccourcis" },
];

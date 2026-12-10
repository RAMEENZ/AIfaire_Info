import Link from "next/link";
import type { ReactNode } from "react";

import Wordmark from "./Wordmark";

/**
 * En-tête commun des pages secondaires (statistiques, tendances, favoris,
 * à propos, fiche d'événement).
 *
 * Chaque page recopiait le sien, et ils avaient divergé : logotype tronqué
 * en « (ai) Faire » sur deux pages sur quatre, lien de droite présent ou non,
 * couleurs de survol absentes en mode sombre. Un seul composant les garde
 * identiques ; la navigation de droite relie les pages secondaires entre
 * elles (la page courante y est marquée, pas masquée, pour que la barre ne
 * change pas de forme d'une page à l'autre).
 */
const PAGES = [
  { href: "/stats", libelle: "Statistiques" },
  { href: "/tendances", libelle: "Tendances" },
  { href: "/favoris", libelle: "Favoris" },
  { href: "/a-propos", libelle: "À propos" },
] as const;

interface Props {
  /** Titre de la page (h1). Absent quand le corps porte déjà le h1. */
  titre?: ReactNode;
  /** Chemin de la page, pour la marquer dans la navigation. */
  courant?: (typeof PAGES)[number]["href"];
  /** Destination du lien de retour (la carte par défaut). */
  retourHref?: string;
  retourLibelle?: string;
}

export default function EnTetePage({
  titre,
  courant,
  retourHref = "/",
  retourLibelle = "Carte",
}: Props) {
  return (
    <header className="flex items-center gap-3 sm:gap-4 px-4 py-3 bg-white dark:bg-gray-800 border-b border-gray-200 dark:border-gray-700 shadow-xs">
      <Link
        href={retourHref}
        className="flex items-center gap-1 text-xs text-gray-500 dark:text-gray-400 hover:text-blue-600 dark:hover:text-blue-400 transition-colors shrink-0"
      >
        <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24" aria-hidden="true">
          <path strokeLinecap="round" strokeLinejoin="round" d="M10 19l-7-7m0 0l7-7m-7 7h18" />
        </svg>
        {retourLibelle}
      </Link>
      <Link href="/" className="shrink-0">
        <Wordmark taille="sm" />
      </Link>
      {titre && <h1 className="text-sm font-semibold text-gray-700 dark:text-gray-200 truncate">{titre}</h1>}
      <nav aria-label="Autres pages" className="ml-auto hidden sm:flex items-center gap-3">
        {PAGES.map((p) =>
          p.href === courant ? (
            <span
              key={p.href}
              aria-current="page"
              className="text-xs font-medium text-gray-800 dark:text-gray-100 border-b-2 border-blue-500 pb-0.5"
            >
              {p.libelle}
            </span>
          ) : (
            <Link
              key={p.href}
              href={p.href}
              className="text-xs text-gray-500 dark:text-gray-400 hover:text-blue-600 dark:hover:text-blue-400 transition-colors pb-0.5 border-b-2 border-transparent"
            >
              {p.libelle}
            </Link>
          ),
        )}
      </nav>
    </header>
  );
}

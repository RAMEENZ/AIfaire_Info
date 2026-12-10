/**
 * Icônes d'interface, en tracés SVG.
 *
 * Les actions et états de l'interface mêlaient tracés et emojis (📅, 🔍, 📍,
 * 🔥, 📰, 📌, ⏪…) : rendus différemment selon le système, de tailles et de
 * couleurs disparates, ils juraient avec les boutons voisins. Les emojis
 * restent réservés aux catégories, dont ils sont l'identité (filtres, badges,
 * marqueurs).
 *
 * Toutes décoratives (`aria-hidden`) : le nom accessible vient du libellé ou de
 * l'`aria-label` du bouton qui les porte.
 */
type Props = { className?: string };

function Trait({ d, className = "w-3 h-3" }: Props & { d: string }) {
  return (
    <svg className={className} fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" d={d} />
    </svg>
  );
}

export function IconeStats(p: Props) {
  return <Trait {...p} d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" />;
}

export function IconeTendances(p: Props) {
  return <Trait {...p} d="M13 7h8m0 0v8m0-8l-8 8-4-4-6 6" />;
}

export function IconePartager(p: Props) {
  return <Trait {...p} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />;
}

export function IconeTelecharger(p: Props) {
  return <Trait {...p} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />;
}

export function IconeHistorique(p: Props) {
  return <Trait {...p} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />;
}

export function IconeCalendrier(p: Props) {
  return <Trait {...p} d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />;
}

export function IconeJournal(p: Props) {
  return <Trait {...p} d="M19 20H5a2 2 0 01-2-2V6a2 2 0 012-2h10a2 2 0 012 2v1m2 13a2 2 0 01-2-2V7m2 13a2 2 0 002-2V9a2 2 0 00-2-2h-2m-4-3H9M7 16h6M7 8h6v4H7V8z" />;
}

export function IconeImprimer(p: Props) {
  return <Trait {...p} d="M17 17h2a2 2 0 002-2v-4a2 2 0 00-2-2H5a2 2 0 00-2 2v4a2 2 0 002 2h2m2 4h6a2 2 0 002-2v-4a2 2 0 00-2-2H9a2 2 0 00-2 2v4a2 2 0 002 2zm8-12V5a2 2 0 00-2-2H9a2 2 0 00-2 2v4h10z" />;
}

export function IconeLoupe(p: Props) {
  return <Trait {...p} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />;
}

/** Punaise : pleine quand l'élément est épinglé. */
export function IconeEpingle({ className = "w-3.5 h-3.5", plein = false }: Props & { plein?: boolean }) {
  return (
    <svg className={className} fill={plein ? "currentColor" : "none"} stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" d="M12 17v5M9 10.76a2 2 0 01-1.11 1.79l-1.78.9A2 2 0 005 15.24V16a1 1 0 001 1h12a1 1 0 001-1v-.76a2 2 0 00-1.11-1.79l-1.78-.9A2 2 0 0115 10.76V7a1 1 0 011-1 2 2 0 000-4H8a2 2 0 000 4 1 1 0 011 1z" />
    </svg>
  );
}

export function IconeRss({ className = "w-3 h-3" }: Props) {
  return (
    <svg className={className} fill="currentColor" viewBox="0 0 20 20" aria-hidden="true">
      <path d="M5 3a1 1 0 000 2c5.523 0 10 4.477 10 10a1 1 0 102 0C17 8.373 11.627 3 5 3z" />
      <path d="M4 9a1 1 0 000 2 7 7 0 017 7 1 1 0 102 0A9 9 0 004 9z" />
      <path d="M3 15a2 2 0 114 0 2 2 0 01-4 0z" />
    </svg>
  );
}

export function IconeRepere({ className = "w-3 h-3" }: Props) {
  return (
    <svg className={className} fill="currentColor" viewBox="0 0 20 20" aria-hidden="true">
      <path fillRule="evenodd" d="M5.05 4.05a7 7 0 119.9 9.9L10 18.9l-4.95-4.95a7 7 0 010-9.9zM10 11a2 2 0 100-4 2 2 0 000 4z" clipRule="evenodd" />
    </svg>
  );
}

/** Densité : cercles concentriques — sans évoquer le feu (🔥 = Incendie). */
export function IconeDensite({ className = "w-3 h-3" }: Props) {
  return (
    <svg className={className} fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="2.5" fill="currentColor" />
      <circle cx="12" cy="12" r="6" opacity="0.6" />
      <circle cx="12" cy="12" r="9.5" opacity="0.3" />
    </svg>
  );
}

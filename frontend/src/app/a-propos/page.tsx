import type { Metadata } from "next";
import Link from "next/link";

import Wordmark from "@/components/Wordmark";

export const metadata: Metadata = {
  title: "À propos — (ai)Faire Info",
  description:
    "(ai)Faire Info agrège l'actualité publique française (météo, crues, séismes, transports, presse) et la géolocalise sur une carte en temps réel.",
};

export default function AProposPage() {
  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gray-900">
      <header className="flex items-center gap-4 px-4 py-3 bg-white dark:bg-gray-800 border-b border-gray-200 dark:border-gray-700 shadow-xs">
        <Link
          href="/"
          className="flex items-center gap-1 text-xs text-gray-500 hover:text-blue-600 transition-colors"
        >
          <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M10 19l-7-7m0 0l7-7m-7 7h18" />
          </svg>
          Retour
        </Link>
        <Wordmark taille="sm" avecInfo={false} />
        <h1 className="text-sm font-semibold text-gray-700 dark:text-gray-200">À propos</h1>
      </header>

      <main className="max-w-2xl mx-auto px-4 py-8 space-y-6 text-sm text-gray-700 dark:text-gray-300 leading-relaxed">
        <section>
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100 mb-2">Qu'est-ce que (ai)Faire Info ?</h2>
          <p>
            Une carte d'actualité géolocalisée pour la France. Le projet agrège en continu les
            sources publiques — Météo-France, Vigicrues, presse nationale et régionale, SNCF,
            Bison Futé, CERT-FR, Santé Publique France — et les affiche sur une carte, enrichis
            par une IA qui extrait le lieu, la catégorie et un résumé de chaque dépêche.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100 mb-2">Sources</h2>
          <p>
            14 connecteurs alimentent la carte : météo, crues, séismes, plus de 800 flux RSS de presse,
            transports, alertes cyber et sanitaires, qualité de l'air, urgences aériennes, réseaux sociaux.
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100 mb-2">Données ouvertes</h2>
          <p>
            Fonds de carte{" "}
            <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer" className="text-blue-600 dark:text-blue-400 hover:underline">
              OpenStreetMap
            </a>
            , contours départementaux IGN Admin Express (Licence Ouverte Etalab), géocodage via la{" "}
            <a href="https://api-adresse.data.gouv.fr" target="_blank" rel="noopener noreferrer" className="text-blue-600 dark:text-blue-400 hover:underline">
              Base Adresse Nationale
            </a>
            .
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100 mb-2">Raccourcis clavier</h2>
          <ul className="space-y-1 text-xs">
            {[
              ["/", "Rechercher"],
              ["↑ / ↓", "Naviguer entre les événements"],
              ["t", "Tendances"],
              ["s", "Statistiques"],
              ["f", "Favoris"],
              ["d", "Effacer le département"],
              ["e", "Copier le lien embed"],
              ["Échap", "Fermer"],
              ["?", "Aide"],
            ].map(([k, a]) => (
              <li key={k} className="flex items-center justify-between">
                <span>{a}</span>
                <kbd className="px-1.5 py-0.5 rounded-[var(--radius)] border border-gray-300 dark:border-gray-600 bg-gray-50 dark:bg-gray-900/40 font-mono text-[10px]">
                  {k}
                </kbd>
              </li>
            ))}
          </ul>
        </section>

        <section className="pt-4 border-t border-gray-200 dark:border-gray-700">
          <p className="text-xs text-gray-500 dark:text-gray-400">
            Projet open source —{" "}
            <a
              href="https://github.com/RAMEENZ/AIfaire_Info"
              target="_blank"
              rel="noopener noreferrer"
              className="text-blue-600 dark:text-blue-400 hover:underline"
            >
              github.com/RAMEENZ/AIfaire_Info
            </a>
          </p>
        </section>
      </main>
    </div>
  );
}

import type { Metadata } from "next";

import EnTetePage from "@/components/EnTetePage";
import { RACCOURCIS } from "@/lib/raccourcis";

export const metadata: Metadata = {
  title: "À propos — (ai)Faire Info",
  description:
    "(ai)Faire Info agrège l'actualité publique française (météo, crues, séismes, transports, presse) et la géolocalise sur une carte en temps réel.",
};

export default function AProposPage() {
  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gray-900">
      <EnTetePage titre="À propos" courant="/a-propos" />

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
            <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer" className="text-blue-600 dark:text-blue-400 underline underline-offset-2 hover:decoration-2">
              OpenStreetMap
            </a>
            , contours départementaux IGN Admin Express (Licence Ouverte Etalab), géocodage via la{" "}
            <a href="https://api-adresse.data.gouv.fr" target="_blank" rel="noopener noreferrer" className="text-blue-600 dark:text-blue-400 underline underline-offset-2 hover:decoration-2">
              Base Adresse Nationale
            </a>
            .
          </p>
          <p className="mt-2">
            Alertes ferroviaires : SNCF, flux SIRI du jeu « Horaires SNCF » du{" "}
            <a href="https://transport.data.gouv.fr/datasets/horaires-sncf" target="_blank" rel="noopener noreferrer" className="text-blue-600 dark:text-blue-400 underline underline-offset-2 hover:decoration-2">
              Point d'Accès National
            </a>{" "}
            (licence ODbL). Événements routiers : Bison Futé, réseau routier national non concédé
            (Licence Ouverte 2.0).
          </p>
        </section>

        <section>
          <h2 className="text-base font-semibold text-gray-900 dark:text-gray-100 mb-2">Raccourcis clavier</h2>
          <ul className="space-y-1.5 text-xs">
            {RACCOURCIS.map((r) => (
              <li key={r.touches} className="flex items-center justify-between gap-3">
                <span>{r.action}</span>
                <kbd className="px-1.5 py-0.5 rounded-[var(--radius)] border border-gray-300 dark:border-gray-600 bg-gray-50 dark:bg-gray-900/40 font-mono text-[10px] whitespace-nowrap">
                  {r.touches}
                </kbd>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-gray-500 dark:text-gray-400">
            Les raccourcis à une touche se désactivent depuis l&apos;aide (touche « ? » ou bouton « ? »
            de l&apos;en-tête), par exemple si vous utilisez la commande vocale.
          </p>
        </section>

        <section className="pt-4 border-t border-gray-200 dark:border-gray-700">
          <p className="text-xs text-gray-500 dark:text-gray-400">
            Projet open source —{" "}
            <a
              href="https://github.com/RAMEENZ/AIfaire_Info"
              target="_blank"
              rel="noopener noreferrer"
              className="text-blue-600 dark:text-blue-400 underline underline-offset-2 hover:decoration-2"
            >
              github.com/RAMEENZ/AIfaire_Info
            </a>
          </p>
        </section>
      </main>
    </div>
  );
}

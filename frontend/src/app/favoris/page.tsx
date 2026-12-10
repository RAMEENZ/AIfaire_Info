"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { format, parseISO } from "date-fns";
import { fr } from "date-fns/locale";

import { CATEGORY_CONFIG, GRAVITE_CONFIG, readableTextColor, varsCategorie } from "@/lib/constants";
import { lireFavoris, retirerFavori, type Favori } from "@/lib/favoris";
import EnTetePage from "@/components/EnTetePage";
import { IconeRepere } from "@/components/Icones";

export default function FavorisPage() {
  // null tant que le stockage n'est pas lu : sinon l'état « aucun favori »
  // s'affichait un instant avant la liste à chaque visite.
  const [favoris, setFavoris] = useState<Favori[] | null>(null);

  useEffect(() => {
    setFavoris(lireFavoris());
  }, []);

  const supprimer = (id: string) => {
    retirerFavori(id);
    setFavoris((prev) => (prev ?? []).filter((f) => f.id !== id));
  };

  return (
    <div className="min-h-screen bg-gray-50 dark:bg-gray-900">
      <EnTetePage titre={favoris ? `Favoris (${favoris.length})` : "Favoris"} courant="/favoris" />

      <main className="max-w-2xl mx-auto px-4 py-8">
        {favoris === null ? null : favoris.length === 0 ? (
          <div className="text-center py-16">
            <p className="text-4xl mb-3 text-gray-300 dark:text-gray-600" aria-hidden="true">★</p>
            <p className="text-sm text-gray-600 dark:text-gray-300 mb-2">Aucun favori pour le moment</p>
            <p className="text-xs text-gray-500 dark:text-gray-400">
              Cliquez sur l&apos;étoile d&apos;un événement pour le retrouver ici.
            </p>
            <Link href="/" className="inline-block mt-4 text-xs text-blue-600 dark:text-blue-400 hover:underline">
              ← Retour à la carte
            </Link>
          </div>
        ) : (
          <>
          <p className="text-xs text-gray-500 dark:text-gray-400 mb-3">
            Enregistrés dans ce navigateur uniquement. Le lien ouvre l&apos;article d&apos;origine.
          </p>
          <ul className="space-y-2">
            {favoris.map((f) => {
              const cat = CATEGORY_CONFIG[f.categorie as keyof typeof CATEGORY_CONFIG];
              const grav = GRAVITE_CONFIG[f.gravite] ?? GRAVITE_CONFIG[0];
              return (
                <li
                  key={f.id}
                  className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-3 flex items-start gap-3 shadow-xs"
                >
                  {/* Icône de la catégorie (le champ `letter` a disparu avec #126 :
                      les initiales « Po », « Cu »… étaient ambiguës). */}
                  <span
                    data-cat={f.categorie}
                    className="cat-teinte w-7 h-7 rounded-full border flex items-center justify-center text-sm shrink-0 mt-0.5"
                    style={varsCategorie(f.categorie)}
                    title={cat?.label ?? f.categorie}
                    role="img"
                    aria-label={cat?.label ?? f.categorie}
                  >
                    <span aria-hidden="true">{cat?.icon ?? "•"}</span>
                  </span>
                  <div className="flex-1 min-w-0">
                    <a
                      href={f.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-sm font-medium text-gray-900 dark:text-gray-100 hover:text-blue-700 dark:hover:text-blue-400 leading-snug block"
                    >
                      {f.titre}
                    </a>
                    <div className="flex flex-wrap items-center gap-1.5 mt-1 text-[10px] text-gray-500 dark:text-gray-400">
                      <span
                        className="px-1.5 py-0.5 rounded-[var(--radius)] font-medium"
                        style={{ backgroundColor: grav.color, color: readableTextColor(grav.color) }}
                      >
                        {grav.label}
                      </span>
                      {f.lieu_nom && (
                        <span className="inline-flex items-center gap-0.5">
                          <IconeRepere className="w-2.5 h-2.5" />
                          {f.lieu_nom}
                        </span>
                      )}
                      <span>
                        {(() => {
                          try {
                            return format(parseISO(f.date_publication), "d MMM yyyy", { locale: fr });
                          } catch {
                            return f.date_publication;
                          }
                        })()}
                      </span>
                    </div>
                  </div>
                  <button
                    onClick={() => supprimer(f.id)}
                    className="p-1 -m-1 rounded-[var(--radius)] text-gray-500 dark:text-gray-400 hover:text-red-600 dark:hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-900/30 transition-colors shrink-0"
                    title="Retirer des favoris"
                    aria-label={`Retirer « ${f.titre} » des favoris`}
                  >
                    <svg className="w-4 h-4" fill="currentColor" viewBox="0 0 20 20" aria-hidden="true">
                      <path fillRule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clipRule="evenodd" />
                    </svg>
                  </button>
                </li>
              );
            })}
          </ul>
          </>
        )}
      </main>
    </div>
  );
}

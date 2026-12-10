"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { format, parseISO } from "date-fns";
import { fr } from "date-fns/locale";

import { CATEGORY_CONFIG, SOURCE_LABELS, API_BASE_URL, varsCategorie } from "@/lib/constants";
import type { StatsData } from "@/lib/api";
import Wordmark from "@/components/Wordmark";

// `categories` : barres aux couleurs des catégories, posées en variables CSS
// (`cat-plein`) pour que le thème sombre puisse les corriger — « Actualité »,
// gris très foncé, disparaissait sur le fond sombre. Sinon, barres bleues.
function BarChart({ data, categories = false }: { data: [string, number][]; categories?: boolean }) {
  const max = Math.max(...data.map(([, v]) => v), 1);
  return (
    <div className="space-y-2">
      {data.map(([key, count]) => {
        const pct = Math.round((count / max) * 100);
        return (
          <div key={key} className="flex items-center gap-2 text-xs">
            <span className="w-28 shrink-0 text-gray-600 dark:text-gray-300 truncate text-right pr-1">
              {CATEGORY_CONFIG[key as keyof typeof CATEGORY_CONFIG]?.label ?? SOURCE_LABELS[key] ?? key}
            </span>
            <div className="flex-1 bg-gray-100 dark:bg-gray-700 rounded-full h-4 overflow-hidden">
              <div
                data-cat={categories ? key : undefined}
                className={`h-full rounded-full flex items-center justify-end pr-1.5 transition-all duration-500 ${
                  categories ? "cat-plein" : "bg-blue-500 text-white"
                }`}
                style={{ width: `${Math.max(pct, 2)}%`, ...(categories ? varsCategorie(key) : {}) }}
              >
                <span className="text-[9px] font-semibold whitespace-nowrap">
                  {count}
                </span>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function Sparkline({ data }: { data: { jour: string; count: number }[] }) {
  const W = 280;
  const H = 48;
  const max = Math.max(...data.map((d) => d.count), 1);
  const step = data.length > 1 ? W / (data.length - 1) : W;
  const points = data.map((d, i) => `${i * step},${H - (d.count / max) * (H - 4) - 2}`).join(" ");
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-12" role="img" aria-label="Évolution sur 7 jours">
        <polyline
          points={points}
          fill="none"
          stroke="#3B82F6"
          strokeWidth="2"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
        {data.map((d, i) => (
          <circle key={d.jour} cx={i * step} cy={H - (d.count / max) * (H - 4) - 2} r="2.5" fill="#3B82F6">
            <title>{`${format(parseISO(d.jour), "d MMM", { locale: fr })} — ${d.count}`}</title>
          </circle>
        ))}
      </svg>
      <div className="flex justify-between text-[9px] text-gray-400 dark:text-gray-500 mt-0.5">
        <span>{format(parseISO(data[0].jour), "d MMM", { locale: fr })}</span>
        <span>{format(parseISO(data[data.length - 1].jour), "d MMM", { locale: fr })}</span>
      </div>
    </div>
  );
}

export default function StatsPage() {
  const [stats, setStats] = useState<StatsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<{ jour: string; count: number }[] | null>(null);

  useEffect(() => {
    fetch(`${API_BASE_URL}/stats`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json() as Promise<StatsData>;
      })
      .then((data) => {
        setStats(data);
        setLoading(false);
      })
      .catch((e: Error) => {
        setError(e.message);
        setLoading(false);
      });
    fetch(`${API_BASE_URL}/stats/history?days=7`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.stats) {
          const byDay = new Map<string, number>();
          for (const row of data.stats as { jour: string; count: number }[]) {
            byDay.set(row.jour, (byDay.get(row.jour) ?? 0) + row.count);
          }
          setHistory(
            Array.from(byDay.entries())
              .sort((a, b) => a[0].localeCompare(b[0]))
              .map(([jour, count]) => ({ jour, count }))
          );
        }
      })
      .catch(() => {});
  }, []);

  const catEntries = stats
    ? (Object.entries(stats.by_categorie) as [string, number][]).sort((a, b) => b[1] - a[1])
    : [];

  const sourceEntries = stats
    ? (Object.entries(stats.by_source) as [string, number][]).sort((a, b) => b[1] - a[1]).slice(0, 15)
    : [];

  function fmtDate(iso: string | null) {
    if (!iso) return "—";
    try {
      return format(parseISO(iso), "d MMM yyyy HH:mm", { locale: fr });
    } catch {
      return iso;
    }
  }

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
        <Wordmark taille="sm" />
        <h1 className="text-sm font-semibold text-gray-700 dark:text-gray-200">Statistiques</h1>
        <Link href="/tendances" className="ml-auto text-xs text-gray-500 hover:text-blue-600 transition-colors">
          Tendances →
        </Link>
      </header>

      <main className="max-w-3xl mx-auto px-4 py-8 space-y-8">
        {loading && (
          <div className="text-center py-16 text-gray-500 dark:text-gray-400">Chargement…</div>
        )}

        {error && (
          <div className="text-center py-16 text-red-500">
            <p className="font-medium mb-1">Erreur de chargement</p>
            <p className="text-sm text-gray-500 dark:text-gray-400">{error}</p>
          </div>
        )}

        {stats && (
          <>
            {/* Summary cards */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              {[
                { label: "Événements total", value: stats.total_events.toLocaleString("fr") },
                { label: "Localisés", value: stats.localized.toLocaleString("fr") },
                { label: "Nationaux", value: stats.national.toLocaleString("fr") },
                {
                  label: "Ratio localisé",
                  value:
                    stats.total_events > 0
                      ? `${Math.round((stats.localized / stats.total_events) * 100)} %`
                      : "—",
                },
              ].map(({ label, value }) => (
                <div
                  key={label}
                  className="bg-white dark:bg-gray-800 rounded-xl border border-gray-200 dark:border-gray-700 p-4 text-center shadow-xs"
                >
                  <p className="text-2xl font-black text-blue-700 dark:text-blue-400">{value}</p>
                  <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">{label}</p>
                </div>
              ))}
            </div>

            {/* Date range */}
            <div className="bg-white dark:bg-gray-800 rounded-xl border border-gray-200 dark:border-gray-700 p-4 shadow-xs text-sm text-gray-600 dark:text-gray-300">
              <p>
                Premier événement :{" "}
                <span className="font-medium text-gray-800 dark:text-gray-100">{fmtDate(stats.oldest_event)}</span>
              </p>
              <p className="mt-1">
                Dernier événement :{" "}
                <span className="font-medium text-gray-800 dark:text-gray-100">{fmtDate(stats.newest_event)}</span>
              </p>
            </div>

            {/* Sparkline 7 jours */}
            {history && history.length > 1 && (
              <section className="bg-white dark:bg-gray-800 rounded-xl border border-gray-200 dark:border-gray-700 p-5 shadow-xs">
                <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-200 mb-3">
                  7 derniers jours <span className="font-normal text-gray-500 dark:text-gray-400">({history.reduce((a, h) => a + h.count, 0).toLocaleString("fr")} événements)</span>
                </h2>
                <Sparkline data={history} />
              </section>
            )}

            {/* By category */}
            <section className="bg-white dark:bg-gray-800 rounded-xl border border-gray-200 dark:border-gray-700 p-5 shadow-xs">
              <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-200 mb-4">Par catégorie</h2>
              <BarChart data={catEntries} categories />
            </section>

            {/* By source */}
            <section className="bg-white dark:bg-gray-800 rounded-xl border border-gray-200 dark:border-gray-700 p-5 shadow-xs">
              <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-200 mb-4">
                Par source <span className="font-normal text-gray-500 dark:text-gray-400">(top 15)</span>
              </h2>
              <BarChart data={sourceEntries} />
            </section>
          </>
        )}
      </main>
    </div>
  );
}

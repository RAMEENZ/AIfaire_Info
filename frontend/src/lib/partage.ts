"use client";

export interface ShareData {
  title: string;
  text?: string;
  url: string;
}

/**
 * Partage natif quand l'API est disponible (mobile principalement), sinon
 * copie dans le presse-papiers. Renvoie "shared" | "copied" | "failed".
 */
export async function partager(data: ShareData): Promise<"shared" | "copied" | "failed"> {
  if (typeof navigator !== "undefined" && typeof navigator.share === "function") {
    try {
      await navigator.share(data);
      return "shared";
    } catch (err) {
      // AbortError = l'utilisateur a annulé — on ne copie pas dans ce cas.
      if (err instanceof Error && err.name === "AbortError") return "failed";
      // Fallback : copie dans le presse-papiers.
    }
  }
  try {
    await navigator.clipboard.writeText(data.url);
    return "copied";
  } catch {
    return "failed";
  }
}

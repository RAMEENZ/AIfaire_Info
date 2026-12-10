/**
 * Code d'intégration de la carte sur un site tiers.
 *
 * Le bouton copiait la seule URL de /embed : il restait à écrire l'iframe à
 * la main (dimensions, bordure, titre accessible). On copie désormais un
 * code prêt à coller. Le titre est obligatoire pour les lecteurs d'écran
 * (WCAG 4.1.2 : un cadre doit être nommé).
 */
export function urlIntegration(origine: string, dept?: string | null): string {
  return `${origine}/embed${dept ? `?dept=${encodeURIComponent(dept)}` : ""}`;
}

export function codeIntegration(origine: string, dept?: string | null): string {
  const src = urlIntegration(origine, dept);
  return (
    `<iframe src="${src}" title="Carte d'actualité (ai)Faire Info" ` +
    `width="100%" height="450" style="border:0" loading="lazy"></iframe>`
  );
}

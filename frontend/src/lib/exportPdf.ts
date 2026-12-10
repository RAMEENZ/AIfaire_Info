"use client";

/**
 * Ouvre le brief dans une fenêtre dédiée, mise en page pour l'impression,
 * puis la boîte de dialogue d'impression du navigateur (qui permet aussi
 * d'enregistrer en PDF). La page principale n'est pas modifiée. Si le
 * navigateur bloque la fenêtre, rien ne se passe.
 */
export function imprimerBrief(titre: string, contenu: string): void {
  const printWindow = window.open("", "_blank", "width=800,height=600");
  if (!printWindow) return;

  const dateStr = new Date().toLocaleDateString("fr-FR", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });

  const html = `<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>${escapeHtml(titre)} — ${dateStr}</title>
<style>
  body { font-family: Georgia, 'Times New Roman', serif; max-width: 680px; margin: 40px auto; padding: 0 20px; color: #1f2937; line-height: 1.6; }
  h1 { font-size: 22px; color: #1d4ed8; border-bottom: 2px solid #1d4ed8; padding-bottom: 8px; }
  .date { color: #6b7280; font-size: 13px; margin-bottom: 24px; }
  p { margin: 8px 0; }
  .section { font-weight: bold; color: #1e40af; margin-top: 20px; font-size: 15px; }
  @media print { body { margin: 0; } }
</style>
</head>
<body>
<h1>${escapeHtml(titre)}</h1>
<p class="date">${dateStr} — (ai)Faire Info</p>
${contenu.split("\n").map((line) => {
  const t = line.trim();
  if (!t) return "";
  if (["Alertes & vigilances", "Actualité générale", "En régions"].includes(t)) {
    return `<p class="section">${escapeHtml(t)}</p>`;
  }
  return `<p>${escapeHtml(t)}</p>`;
}).join("\n")}
</body>
</html>`;

  printWindow.document.write(html);
  printWindow.document.close();
  printWindow.focus();
  setTimeout(() => printWindow.print(), 250);
}

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

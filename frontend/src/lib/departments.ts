// Table code département → nom (métropole + DOM). Utilisée par le sélecteur
// d'alertes pour laisser l'utilisateur choisir les départements à surveiller.
export const DEPT_CODE_TO_NAME: Record<string, string> = {
  "01": "Ain", "02": "Aisne", "03": "Allier", "04": "Alpes-de-Haute-Provence",
  "05": "Hautes-Alpes", "06": "Alpes-Maritimes", "07": "Ardèche", "08": "Ardennes",
  "09": "Ariège", "10": "Aube", "11": "Aude", "12": "Aveyron",
  "13": "Bouches-du-Rhône", "14": "Calvados", "15": "Cantal", "16": "Charente",
  "17": "Charente-Maritime", "18": "Cher", "19": "Corrèze", "2A": "Corse-du-Sud",
  "2B": "Haute-Corse", "21": "Côte-d'Or", "22": "Côtes-d'Armor", "23": "Creuse",
  "24": "Dordogne", "25": "Doubs", "26": "Drôme", "27": "Eure",
  "28": "Eure-et-Loir", "29": "Finistère", "30": "Gard", "31": "Haute-Garonne",
  "32": "Gers", "33": "Gironde", "34": "Hérault", "35": "Ille-et-Vilaine",
  "36": "Indre", "37": "Indre-et-Loire", "38": "Isère", "39": "Jura",
  "40": "Landes", "41": "Loir-et-Cher", "42": "Loire", "43": "Haute-Loire",
  "44": "Loire-Atlantique", "45": "Loiret", "46": "Lot", "47": "Lot-et-Garonne",
  "48": "Lozère", "49": "Maine-et-Loire", "50": "Manche", "51": "Marne",
  "52": "Haute-Marne", "53": "Mayenne", "54": "Meurthe-et-Moselle", "55": "Meuse",
  "56": "Morbihan", "57": "Moselle", "58": "Nièvre", "59": "Nord",
  "60": "Oise", "61": "Orne", "62": "Pas-de-Calais", "63": "Puy-de-Dôme",
  "64": "Pyrénées-Atlantiques", "65": "Hautes-Pyrénées", "66": "Pyrénées-Orientales",
  "67": "Bas-Rhin", "68": "Haut-Rhin", "69": "Rhône", "70": "Haute-Saône",
  "71": "Saône-et-Loire", "72": "Sarthe", "73": "Savoie", "74": "Haute-Savoie",
  "75": "Paris", "76": "Seine-Maritime", "77": "Seine-et-Marne", "78": "Yvelines",
  "79": "Deux-Sèvres", "80": "Somme", "81": "Tarn", "82": "Tarn-et-Garonne",
  "83": "Var", "84": "Vaucluse", "85": "Vendée", "86": "Vienne",
  "87": "Haute-Vienne", "88": "Vosges", "89": "Yonne", "90": "Territoire de Belfort",
  "91": "Essonne", "92": "Hauts-de-Seine", "93": "Seine-Saint-Denis",
  "94": "Val-de-Marne", "95": "Val-d'Oise",
  "971": "Guadeloupe", "972": "Martinique", "973": "Guyane",
  "974": "La Réunion", "976": "Mayotte",
};

// Liste triée (code, nom) pour l'affichage dans le sélecteur.
export const DEPT_LIST: { code: string; name: string }[] = Object.entries(
  DEPT_CODE_TO_NAME
).map(([code, name]) => ({ code, name }));

/**
 * Extrait le code département d'un événement à partir de son code INSEE.
 * INSEE commune = 5 caractères (2 dépt + 3 commune) ; la Corse utilise 2A/2B.
 * Retourne null si indéterminable (événement national sans code).
 */
export function deptCodeFromInsee(insee: string | null): string | null {
  if (!insee) return null;
  const s = insee.trim().toUpperCase();
  // Corse : codes commune 2A0xx / 2B0xx
  if (s.startsWith("2A")) return "2A";
  if (s.startsWith("2B")) return "2B";
  // Outre-mer : 3 chiffres (971–976 DOM, 986–988 COM Pacifique)
  if (/^97\d/.test(s) || /^98\d/.test(s)) return s.slice(0, 3);
  // Métropole : 2 premiers chiffres
  if (/^\d{2}/.test(s)) return s.slice(0, 2);
  return null;
}

// Code région INSEE (découpage 2016) de chaque département métropolitain.
const DEPARTEMENTS_PAR_REGION: Record<string, string[]> = {
  "11": ["75", "77", "78", "91", "92", "93", "94", "95"], // Île-de-France
  "24": ["18", "28", "36", "37", "41", "45"], // Centre-Val de Loire
  "27": ["21", "25", "39", "58", "70", "71", "89", "90"], // Bourgogne-Franche-Comté
  "28": ["14", "27", "50", "61", "76"], // Normandie
  "32": ["02", "59", "60", "62", "80"], // Hauts-de-France
  "44": ["08", "10", "51", "52", "54", "55", "57", "67", "68", "88"], // Grand Est
  "52": ["44", "49", "53", "72", "85"], // Pays de la Loire
  "53": ["22", "29", "35", "56"], // Bretagne
  "75": ["16", "17", "19", "23", "24", "33", "40", "47", "64", "79", "86", "87"], // Nouvelle-Aquitaine
  "76": ["09", "11", "12", "30", "31", "32", "34", "46", "48", "65", "66", "81", "82"], // Occitanie
  "84": ["01", "03", "07", "15", "26", "38", "42", "43", "63", "69", "73", "74"], // Auvergne-Rhône-Alpes
  "93": ["04", "05", "06", "13", "83", "84"], // Provence-Alpes-Côte d'Azur
  "94": ["2A", "2B"], // Corse
};

// Outre-mer : la région (ou collectivité) porte le code du département.
const OUTRE_MER = ["971", "972", "973", "974", "975", "976", "977", "978", "986", "987", "988"];

/** Même table que app/departements.py côté backend. */
export const REGION_DU_DEPARTEMENT: Record<string, string> = {
  ...Object.fromEntries(
    Object.entries(DEPARTEMENTS_PAR_REGION).flatMap(([region, depts]) => depts.map((d) => [d, region]))
  ),
  ...Object.fromEntries(OUTRE_MER.map((c) => [c, c])),
};

type Rattachement = { lieu_code_insee: string | null; lieu_niveau: string };

/**
 * Un événement concerne-t-il ce département ?
 *
 * `lieu_code_insee` porte un code commune ou département, qui commence par le
 * code du département — mais un code de RÉGION pour un événement régional
 * (« 76 » = Occitanie). Le seul préfixe rangeait l'actualité d'Occitanie en
 * Seine-Maritime et ne la montrait jamais en Haute-Garonne. Règle commune
 * avec l'API (`filtre_departement`).
 */
export function concerneLeDepartement(e: Rattachement, dept: string): boolean {
  if (!e.lieu_code_insee || !dept) return false;
  if (e.lieu_niveau === "region") return e.lieu_code_insee === REGION_DU_DEPARTEMENT[dept.toUpperCase()];
  return e.lieu_code_insee.startsWith(dept.toUpperCase());
}

/**
 * Département d'un événement, pour les agrégats par département (carte) ;
 * null pour un événement national ou régional métropolitain, qui n'en a pas.
 */
export function deptDeLEvenement(e: Rattachement): string | null {
  const dept = deptCodeFromInsee(e.lieu_code_insee);
  if (e.lieu_niveau === "region" && dept !== null && dept.length === 2) return null;
  return dept;
}

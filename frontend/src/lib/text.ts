// Utilitaires de texte : identifiants, parsing de listes d'éléments, séquences.

/** Transforme un libellé en identifiant valide (sans accent, minuscules, underscores, commence par une lettre). */
export function slugifyToIdentifier(label: string): string {
  const slug = label
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return /^[a-z]/.test(slug) ? slug.slice(0, 63) : slug ? `c_${slug}`.slice(0, 63) : "";
}

/** Découpe un texte libre (retours à la ligne, virgules, points-virgules) en éléments uniques non vides. */
export function parseElementList(text: string): string[] {
  const items = text.split(/[\n,;]+/).map((item) => item.trim()).filter((item) => item !== "");
  return Array.from(new Set(items));
}

/** Génère une séquence « prefixe01 … prefixeN ». */
export function generateSequence(prefix: string, firstNumber: number, count: number, padWidth: number): string[] {
  return Array.from({ length: count }, (_, i) => `${prefix}${String(firstNumber + i).padStart(padWidth, "0")}`);
}

/** Convertit un texte saisi en nombre ; renvoie null si vide, NaN si invalide. Accepte la virgule décimale. */
export function parseLooseNumber(text: string): number | null {
  const cleaned = text.trim().replace(",", ".");
  if (cleaned === "") return null;
  return /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(cleaned) ? Number(cleaned) : Number.NaN;
}

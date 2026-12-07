// Utilitaires de texte : identifiants, listes d'éléments, séquences, nombres saisis.

/** Transforme un libellé en identifiant valide (sans accent, minuscules, underscores, commence par une lettre). */
export function slugifyToIdentifier(label) {
  const slug = label
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return /^[a-z]/.test(slug) ? slug.slice(0, 63) : slug ? `c_${slug}`.slice(0, 63) : "";
}

/** Découpe un texte libre (retours à la ligne, virgules, points-virgules) en éléments uniques non vides. */
export function parseElementList(text) {
  const items = text.split(/[\n,;]+/).map((item) => item.trim()).filter((item) => item !== "");
  return Array.from(new Set(items));
}

/** Découpe un texte « un n-uplet par ligne » (éléments séparés par « . », virgule, point-virgule ou tabulation, comme `i1.j1`
 * en GAMS) en n-uplets uniques. Les lignes vides sont ignorées. */
export function parseTupleList(text) {
  const seen = new Set();
  const tuples = [];
  for (const line of text.split("\n")) {
    const members = line.split(/[.,;\t]+/).map((item) => item.trim()).filter((item) => item !== "");
    const key = members.join("\u0000");
    if (members.length === 0 || seen.has(key)) continue;
    seen.add(key);
    tuples.push(members);
  }
  return tuples;
}

/** Génère une séquence « prefixe01 … prefixeN ». */
export function generateSequence(prefix, firstNumber, count, padWidth) {
  return Array.from({ length: count }, (_, i) => `${prefix}${String(firstNumber + i).padStart(padWidth, "0")}`);
}

/** Convertit un texte saisi en nombre : null si vide, NaN si invalide. Accepte la virgule décimale. */
export function parseLooseNumber(text) {
  const cleaned = text.trim().replace(",", ".");
  if (cleaned === "") return null;
  return /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(cleaned) ? Number(cleaned) : Number.NaN;
}

/** Produit cartésien d'une liste de listes d'éléments, dans l'ordre naturel. */
export function cartesianProduct(lists) {
  return lists.reduce((combinations, list) => combinations.flatMap((prefix) => list.map((element) => [...prefix, element])), [[]]);
}

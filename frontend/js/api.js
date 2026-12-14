// Client HTTP minimal : une fonction par appel d'API ; les erreurs métier remontent avec un message lisible.

/** Erreur renvoyée par l'API : `message` est le texte « detail » du backend, affichable tel quel. */
export class ApiError extends Error {
  constructor(message, statusCode) {
    super(message);
    this.statusCode = statusCode;
  }
}

/** Le backend est injoignable (arrêté, pas lancé, ou page servie par autre chose qu'un backend GUImodGMS). */
export class BackendUnreachableError extends ApiError {
  constructor() {
    super("Le backend ne répond pas. Lancez-le (voir le guide), puis réessayez.", 0);
  }
}

/**
 * Indique si une réponse HTTP ne peut pas venir du backend GUImodGMS : un vrai backend répond toujours en JSON
 * (même pour les erreurs). Une page HTML (serveur statique, page d'erreur d'un proxy) ou un 502/503/504 sans JSON
 * signifie qu'il n'est pas là.
 */
export function looksLikeMissingBackend(statusCode, contentType) {
  const isJson = (contentType ?? "").includes("json");
  if (isJson) return false;
  return (contentType ?? "").includes("html") || [502, 503, 504].includes(statusCode);
}

/** Signale à l'application que le backend est injoignable (elle affiche alors l'aide au démarrage). */
function announceBackendUnreachable() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event("backend-unreachable"));
  return new BackendUnreachableError();
}

/** Envoie une requête JSON et renvoie la réponse décodée (undefined pour un 204). */
async function sendRequest(method, path, body) {
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw announceBackendUnreachable(); // réseau coupé, connexion refusée : le serveur ne tourne pas
  }
  if (looksLikeMissingBackend(response.status, response.headers.get("content-type"))) throw announceBackendUnreachable();
  if (!response.ok) {
    let message = `Erreur ${response.status}`;
    try {
      const errorBody = await response.json();
      if (typeof errorBody.detail === "string") message = errorBody.detail;
      else if (Array.isArray(errorBody.detail)) message = errorBody.detail.map((d) => d.msg).join(" ; ");
    } catch {
      /* corps non JSON : message générique conservé */
    }
    throw new ApiError(message, response.status);
  }
  return response.status === 204 ? undefined : response.json();
}

/** Encode un fichier binaire (ex. GDX) en base64 pour l'envoyer dans une requête JSON. */
export async function encodeFileToBase64(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const chunkSize = 0x8000; // évite de dépasser la limite d'arguments de fromCharCode
  let binary = "";
  for (let start = 0; start < bytes.length; start += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(start, start + chunkSize));
  }
  return btoa(binary);
}

export const api = {
  getStudy: () => sendRequest("GET", "/study"),

  createSet: (set) => sendRequest("POST", "/sets", set),
  updateSet: (set) => sendRequest("PUT", `/sets/${set.name}`, set),
  deleteSet: (name) => sendRequest("DELETE", `/sets/${name}`),

  createComponent: (component) => sendRequest("POST", "/components", component),
  updateComponent: (component) => sendRequest("PUT", `/components/${component.name}`, component),
  deleteComponent: (name) => sendRequest("DELETE", `/components/${name}`),

  /** Adresse de téléchargement du fichier XML d'un composant (le serveur répond avec Content-Disposition: attachment). */
  componentExportUrl: (name, includeValues) => `/api/components/${encodeURIComponent(name)}/export?include_values=${includeValues}`,
  previewComponentImport: (xmlText) => sendRequest("POST", "/components/import/preview", { xml_text: xmlText }),
  importComponent: (xmlText, conflictPolicy) => sendRequest("POST", "/components/import", { xml_text: xmlText, conflict_policy: conflictPolicy }),

  /** Adresse de téléchargement du GDX de l'étude ; avec `runId`, il contient aussi les sorties de ce calcul. */
  gdxExportUrl: (runId) => `/api/gdx/export${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`,
  inspectGdx: (gdxBase64) => sendRequest("POST", "/gdx/inspect", { gdx_base64: gdxBase64 }),
  // Import de modèle : déclare ensembles, paramètres, sorties et composants (aucune valeur).
  previewGdxModelImport: (gdxBase64, selection) => sendRequest("POST", "/gdx/model/preview", { gdx_base64: gdxBase64, selection }),
  importGdxModel: (gdxBase64, selection) => sendRequest("POST", "/gdx/model/import", { gdx_base64: gdxBase64, selection }),
  // Import de données : remplit éléments et valeurs de ce que le modèle déclare déjà.
  previewGdxDataImport: (gdxBase64, selection) => sendRequest("POST", "/gdx/data/preview", { gdx_base64: gdxBase64, selection }),
  importGdxData: (gdxBase64, selection, fileName) => sendRequest("POST", "/gdx/data/import", { gdx_base64: gdxBase64, selection, file_name: fileName }),

  /** Adresse de téléchargement du fichier de projet (JSON) ; valeurs et historique des calculs sont facultatifs. */
  projectExportUrl: (includeValues, includeRuns) => `/api/project/export?include_values=${includeValues}&include_runs=${includeRuns}`,
  previewProjectImport: (projectText) => sendRequest("POST", "/project/import/preview", { project_text: projectText }),
  importProject: (projectText) => sendRequest("POST", "/project/import", { project_text: projectText }),

  createParameter: (parameter) => sendRequest("POST", "/parameters", parameter),
  updateParameter: (parameter) => sendRequest("PUT", `/parameters/${parameter.name}`, parameter),
  deleteParameter: (name) => sendRequest("DELETE", `/parameters/${name}`),
  getParameterValues: (name) => sendRequest("GET", `/parameters/${name}/values`),
  replaceParameterValues: (name, entries) => sendRequest("PUT", `/parameters/${name}/values`, { entries }),
  importParameterValuesCsv: (name, csvText) => sendRequest("POST", `/parameters/${name}/values/import-csv`, { csv_text: csvText }),

  createCurve: (curve) => sendRequest("POST", "/curves", curve),
  updateCurve: (curve) => sendRequest("PUT", `/curves/${curve.curve_id}`, curve),
  deleteCurve: (curveId) => sendRequest("DELETE", `/curves/${curveId}`),

  createOutput: (output) => sendRequest("POST", "/outputs", output),
  updateOutput: (output) => sendRequest("PUT", `/outputs/${output.name}`, output),
  deleteOutput: (name) => sendRequest("DELETE", `/outputs/${name}`),

  getRunSettings: () => sendRequest("GET", "/run-settings"),
  updateRunSettings: (settings) => sendRequest("PUT", "/run-settings", settings),
  getModelInputPreview: () => sendRequest("GET", "/model-input-preview"),
  startRun: (label, scenarioId = null) => sendRequest("POST", "/runs", { label, scenario_id: scenarioId }),

  listScenarios: () => sendRequest("GET", "/scenarios"),
  createScenario: (label, description = "") => sendRequest("POST", "/scenarios", { label, description }),
  updateScenario: (scenarioId, { label, description = "", captureCurrent = false }) =>
    sendRequest("PUT", `/scenarios/${scenarioId}`, { label, description, capture_current: captureCurrent }),
  duplicateScenario: (scenarioId, label) => sendRequest("POST", `/scenarios/${scenarioId}/duplicate`, { label }),
  applyScenario: (scenarioId) => sendRequest("POST", `/scenarios/${scenarioId}/apply`),
  deleteScenario: (scenarioId) => sendRequest("DELETE", `/scenarios/${scenarioId}`),
  /** Paramètres dont les valeurs diffèrent entre deux scénarios ; « current » désigne les valeurs actuelles. */
  compareScenarios: (left, right) => sendRequest("GET", `/scenarios/differences?left=${encodeURIComponent(left)}&right=${encodeURIComponent(right)}`),
  listRuns: () => sendRequest("GET", "/runs"),
  getRun: (runId) => sendRequest("GET", `/runs/${runId}`),
  deleteRun: (runId) => sendRequest("DELETE", `/runs/${runId}`),
  listRunOutputs: (runId) => sendRequest("GET", `/runs/${runId}/outputs`),
  getRunOutputValues: (runId, outputName) => sendRequest("GET", `/runs/${runId}/outputs/${outputName}`),
};

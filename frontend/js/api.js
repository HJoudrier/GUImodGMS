// Client HTTP minimal : une fonction par appel d'API ; les erreurs métier remontent avec un message lisible.

/** Erreur renvoyée par l'API : `message` est le texte « detail » du backend, affichable tel quel. */
export class ApiError extends Error {
  constructor(message, statusCode) {
    super(message);
    this.statusCode = statusCode;
  }
}

/** Envoie une requête JSON et renvoie la réponse décodée (undefined pour un 204). */
async function sendRequest(method, path, body) {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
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

  createParameter: (parameter) => sendRequest("POST", "/parameters", parameter),
  updateParameter: (parameter) => sendRequest("PUT", `/parameters/${parameter.name}`, parameter),
  deleteParameter: (name) => sendRequest("DELETE", `/parameters/${name}`),
  getParameterValues: (name) => sendRequest("GET", `/parameters/${name}/values`),
  replaceParameterValues: (name, entries) => sendRequest("PUT", `/parameters/${name}/values`, { entries }),
  importParameterValuesCsv: (name, csvText) => sendRequest("POST", `/parameters/${name}/values/import-csv`, { csv_text: csvText }),

  createOutput: (output) => sendRequest("POST", "/outputs", output),
  updateOutput: (output) => sendRequest("PUT", `/outputs/${output.name}`, output),
  deleteOutput: (name) => sendRequest("DELETE", `/outputs/${name}`),

  getRunSettings: () => sendRequest("GET", "/run-settings"),
  updateRunSettings: (settings) => sendRequest("PUT", "/run-settings", settings),
  getModelInputPreview: () => sendRequest("GET", "/model-input-preview"),
  startRun: (label) => sendRequest("POST", "/runs", { label }),
  listRuns: () => sendRequest("GET", "/runs"),
  getRun: (runId) => sendRequest("GET", `/runs/${runId}`),
  deleteRun: (runId) => sendRequest("DELETE", `/runs/${runId}`),
  listRunOutputs: (runId) => sendRequest("GET", `/runs/${runId}/outputs`),
  getRunOutputValues: (runId, outputName) => sendRequest("GET", `/runs/${runId}/outputs/${outputName}`),
};

// Client HTTP minimal : une fonction par appel d'API, erreurs métier remontées avec un message lisible.

import type {
  ComponentDefinition, OutputDefinition, ParameterDefinition, RunRecord, RunSettings,
  SetDefinition, StudyOverview, ValueEntry, ValuesResponse,
} from "./types";

/** Erreur renvoyée par l'API : `message` est le texte « detail » du backend, affichable tel quel. */
export class ApiError extends Error {
  constructor(message: string, public readonly statusCode: number) {
    super(message);
  }
}

/** Envoie une requête JSON et renvoie la réponse décodée (ou undefined pour un 204). */
async function sendRequest<T>(method: string, path: string, body?: unknown): Promise<T> {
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
      else if (Array.isArray(errorBody.detail)) message = errorBody.detail.map((d: { msg: string }) => d.msg).join(" ; ");
    } catch {
      /* corps non JSON : on garde le message générique */
    }
    throw new ApiError(message, response.status);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const api = {
  getStudy: () => sendRequest<StudyOverview>("GET", "/study"),

  createSet: (set: SetDefinition) => sendRequest<SetDefinition>("POST", "/sets", set),
  updateSet: (set: SetDefinition) => sendRequest<SetDefinition>("PUT", `/sets/${set.name}`, set),
  deleteSet: (name: string) => sendRequest<void>("DELETE", `/sets/${name}`),

  createComponent: (component: ComponentDefinition) => sendRequest<ComponentDefinition>("POST", "/components", component),
  updateComponent: (component: ComponentDefinition) => sendRequest<ComponentDefinition>("PUT", `/components/${component.name}`, component),
  deleteComponent: (name: string) => sendRequest<void>("DELETE", `/components/${name}`),

  createParameter: (parameter: ParameterDefinition) => sendRequest<ParameterDefinition>("POST", "/parameters", parameter),
  updateParameter: (parameter: ParameterDefinition) => sendRequest<ParameterDefinition>("PUT", `/parameters/${parameter.name}`, parameter),
  deleteParameter: (name: string) => sendRequest<void>("DELETE", `/parameters/${name}`),
  getParameterValues: (name: string) => sendRequest<ValuesResponse>("GET", `/parameters/${name}/values`),
  replaceParameterValues: (name: string, entries: ValueEntry[]) =>
    sendRequest<ValuesResponse>("PUT", `/parameters/${name}/values`, { entries }),
  importParameterValuesCsv: (name: string, csvText: string) =>
    sendRequest<ValuesResponse>("POST", `/parameters/${name}/values/import-csv`, { csv_text: csvText }),

  createOutput: (output: OutputDefinition) => sendRequest<OutputDefinition>("POST", "/outputs", output),
  updateOutput: (output: OutputDefinition) => sendRequest<OutputDefinition>("PUT", `/outputs/${output.name}`, output),
  deleteOutput: (name: string) => sendRequest<void>("DELETE", `/outputs/${name}`),

  getRunSettings: () => sendRequest<RunSettings>("GET", "/run-settings"),
  updateRunSettings: (settings: RunSettings) => sendRequest<RunSettings>("PUT", "/run-settings", settings),
  getModelInputPreview: () => sendRequest<{ text: string }>("GET", "/model-input-preview"),
  startRun: (label: string) => sendRequest<RunRecord>("POST", "/runs", { label }),
  listRuns: () => sendRequest<RunRecord[]>("GET", "/runs"),
  getRun: (runId: string) => sendRequest<RunRecord>("GET", `/runs/${runId}`),
  deleteRun: (runId: string) => sendRequest<void>("DELETE", `/runs/${runId}`),
  listRunOutputs: (runId: string) => sendRequest<string[]>("GET", `/runs/${runId}/outputs`),
  getRunOutputValues: (runId: string, outputName: string) =>
    sendRequest<ValuesResponse>("GET", `/runs/${runId}/outputs/${outputName}`),
};

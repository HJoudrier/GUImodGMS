// État partagé : structure de l'étude en mémoire, avec évènement de changement.

import { api } from "./api.js";

export const state = {
  /** Dernière structure chargée : { sets, components, parameters, outputs } ou null. */
  study: null,
  setsByName: new Map(),
  componentsByName: new Map(),
};

/** Charge la structure de l'étude et met à jour les index par nom. Ne prévient personne. */
export async function loadStudy() {
  const study = await api.getStudy();
  state.study = study;
  state.setsByName = new Map(study.sets.map((set) => [set.name, set]));
  state.componentsByName = new Map(study.components.map((component) => [component.name, component]));
  return study;
}

/** Recharge l'étude puis demande à l'application de redessiner la page courante et la barre latérale. */
export async function reloadStudyAndRefreshViews() {
  await loadStudy();
  window.dispatchEvent(new Event("study-changed"));
}

// Hooks de données (TanStack Query) : un hook par ressource, avec invalidation centralisée.

import { useMemo } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type { ComponentDefinition, SetDefinition, StudyOverview } from "./types";

/** Structure complète de l'étude (ensembles, composants, paramètres, sorties). */
export function useStudy() {
  return useQuery({ queryKey: ["study"], queryFn: api.getStudy });
}

/** Étude + index par nom pour retrouver rapidement un ensemble ou un composant. */
export function useStudyIndex(): {
  study: StudyOverview | undefined;
  setsByName: Map<string, SetDefinition>;
  componentsByName: Map<string, ComponentDefinition>;
  isLoading: boolean;
  error: Error | null;
} {
  const { data, isLoading, error } = useStudy();
  const setsByName = useMemo(() => new Map((data?.sets ?? []).map((s) => [s.name, s])), [data]);
  const componentsByName = useMemo(() => new Map((data?.components ?? []).map((c) => [c.name, c])), [data]);
  return { study: data, setsByName, componentsByName, isLoading, error: error as Error | null };
}

/** Valeurs saisies d'un paramètre. */
export function useParameterValues(parameterName: string) {
  return useQuery({ queryKey: ["parameter-values", parameterName], queryFn: () => api.getParameterValues(parameterName) });
}

/** Historique des calculs ; se rafraîchit tant qu'un calcul est en cours. */
export function useRuns() {
  return useQuery({
    queryKey: ["runs"],
    queryFn: api.listRuns,
    refetchInterval: (query) => (query.state.data?.some((run) => run.status === "running") ? 1500 : false),
  });
}

/** Un calcul précis, rafraîchi tant qu'il est en cours. */
export function useRun(runId: string | undefined) {
  return useQuery({
    queryKey: ["run", runId],
    queryFn: () => api.getRun(runId!),
    enabled: !!runId,
    refetchInterval: (query) => (query.state.data?.status === "running" ? 1500 : false),
  });
}

/** Noms des sorties disponibles pour un calcul. */
export function useRunOutputNames(runId: string | undefined, enabled: boolean) {
  return useQuery({ queryKey: ["run-outputs", runId], queryFn: () => api.listRunOutputs(runId!), enabled: !!runId && enabled });
}

/** Valeurs d'une sortie pour un calcul. */
export function useRunOutputValues(runId: string | undefined, outputName: string) {
  return useQuery({
    queryKey: ["run-output-values", runId, outputName],
    queryFn: () => api.getRunOutputValues(runId!, outputName),
    enabled: !!runId,
  });
}

/** Renvoie une fonction qui recharge la structure de l'étude et les valeurs (après une modification). */
export function useRefreshStudy() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: ["study"] });
    void queryClient.invalidateQueries({ queryKey: ["parameter-values"] });
  };
}

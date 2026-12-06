// Types miroirs des schémas JSON de l'API backend.

export interface SetDefinition {
  name: string;
  label: string;
  elements: string[];
  parent_set_name: string | null;
  is_time_axis: boolean;
  description: string;
}

export interface ComponentDefinition {
  name: string;
  label: string;
  description: string;
  color: string;
}

export interface ParameterDefinition {
  name: string;
  label: string;
  unit: string;
  description: string;
  dimension_set_names: string[];
  component_name: string | null;
  default_value: number | null;
}

export interface OutputDefinition {
  name: string;
  label: string;
  unit: string;
  description: string;
  dimension_set_names: string[];
  component_name: string | null;
}

export interface StudyOverview {
  sets: SetDefinition[];
  components: ComponentDefinition[];
  parameters: ParameterDefinition[];
  outputs: OutputDefinition[];
}

export interface ValueEntry {
  index: string[];
  value: number;
}

export interface ValuesResponse {
  name: string;
  dimension_set_names: string[];
  entries: ValueEntry[];
}

export type RunStatus = "running" | "succeeded" | "failed";

export interface RunRecord {
  run_id: string;
  label: string;
  status: RunStatus;
  runner_kind: string;
  created_at: string;
  finished_at: string | null;
  log_text: string;
  error_message: string;
}

export interface RunSettings {
  runner_kind: string;
  gams_executable_path: string;
  gdxdump_executable_path: string;
  model_file_path: string;
  extra_gams_arguments: string;
}

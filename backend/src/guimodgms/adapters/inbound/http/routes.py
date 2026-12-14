"""Routes REST (adaptateur entrant) : traduisent les requêtes HTTP en appels aux cas d'usage."""

from __future__ import annotations

import base64
import binascii
from urllib.parse import quote

from fastapi import APIRouter, Response

from guimodgms.adapters.inbound.http.schemas import (
    ComponentFileSchema,
    GdxFileSchema,
    GdxDataImportRequestSchema,
    GdxDataPreviewRequestSchema,
    GdxModelImportRequestSchema,
    GdxImportResultSchema,
    GdxInspectionSchema,
    GdxPreviewRequestSchema,
    GdxPreviewSchema,
    ComponentImportSchema,
    ComponentSchema,
    CurveSchema,
    CsvImportSchema,
    ImportPreviewSchema,
    ImportResultSchema,
    ModelInputPreviewSchema,
    OutputSchema,
    ParameterSchema,
    ProjectCountsSchema,
    ProjectFileSchema,
    ProjectPreviewSchema,
    RunSchema,
    RunSettingsSchema,
    ScenarioApplyResultSchema,
    ScenarioCreateSchema,
    ScenarioDuplicateSchema,
    ScenarioSchema,
    ScenarioUpdateSchema,
    ParameterDifferenceSchema,
    SetSchema,
    StartRunSchema,
    StudyOverviewSchema,
    ValuesPayloadSchema,
    ValuesResponseSchema,
)
from guimodgms.application.use_cases.component_exchange_use_cases import ComponentExchangeUseCases
from guimodgms.application.use_cases.gdx_exchange_use_cases import GdxExchangeUseCases, GdxImportResult
from guimodgms.application.use_cases.parameter_value_use_cases import ParameterValueUseCases
from guimodgms.application.use_cases.project_exchange_use_cases import ProjectExchangeUseCases
from guimodgms.application.use_cases.run_use_cases import RunUseCases
from guimodgms.application.use_cases.scenario_use_cases import ScenarioUseCases
from guimodgms.application.use_cases.structure_use_cases import StructureUseCases
from guimodgms.domain.errors import ValidationFailure


def build_api_router(
    structure: StructureUseCases,
    parameter_values: ParameterValueUseCases,
    runs: RunUseCases,
    component_exchange: ComponentExchangeUseCases,
    gdx_exchange: GdxExchangeUseCases,
    project_exchange: ProjectExchangeUseCases,
    scenarios: ScenarioUseCases,
) -> APIRouter:
    """Construit le routeur de l'API en lui injectant les cas d'usage (aucun état global)."""
    router = APIRouter(prefix="/api")

    @router.get("/health")
    def read_health() -> dict[str, str]:
        """Vérifie que le serveur répond."""
        return {"status": "ok"}

    # ------------------------------------------------------------------ étude

    @router.get("/study", response_model=StudyOverviewSchema)
    def read_study_overview():
        """Renvoie ensembles, composants, paramètres et sorties en une seule requête."""
        return StudyOverviewSchema.from_domain(structure.get_study_overview())

    # ------------------------------------------------------------------ ensembles

    @router.post("/sets", response_model=SetSchema, status_code=201)
    def create_set(payload: SetSchema):
        """Crée un ensemble."""
        return SetSchema.from_domain(structure.create_set(payload.to_domain()))

    @router.put("/sets/{set_name}", response_model=SetSchema)
    def update_set(set_name: str, payload: SetSchema):
        """Modifie un ensemble existant."""
        _ensure_same_name(set_name, payload.name)
        return SetSchema.from_domain(structure.update_set(payload.to_domain()))

    @router.delete("/sets/{set_name}", status_code=204)
    def delete_set(set_name: str):
        """Supprime un ensemble inutilisé."""
        structure.delete_set(set_name)

    # ------------------------------------------------------------------ composants

    @router.post("/components", response_model=ComponentSchema, status_code=201)
    def create_component(payload: ComponentSchema):
        """Crée un composant."""
        return ComponentSchema.from_domain(structure.create_component(payload.to_domain()))

    @router.put("/components/{component_name}", response_model=ComponentSchema)
    def update_component(component_name: str, payload: ComponentSchema):
        """Modifie un composant."""
        _ensure_same_name(component_name, payload.name)
        return ComponentSchema.from_domain(structure.update_component(payload.to_domain()))

    @router.delete("/components/{component_name}", status_code=204)
    def delete_component(component_name: str):
        """Supprime un composant (ses paramètres deviennent non rattachés)."""
        structure.delete_component(component_name)

    # ------------------------------------------------------------------ échange de composants (XML)

    @router.get("/components/{component_name}/export")
    def export_component(component_name: str, include_values: bool = False):
        """Télécharge un composant (ensembles, paramètres, sorties, valeurs en option) sous forme de fichier XML."""
        xml_text = component_exchange.export_component(component_name, include_values)
        return Response(
            content=xml_text, media_type="application/xml; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename=\"{component_name}.xml\"; filename*=UTF-8''{quote(component_name)}.xml"},
        )

    @router.post("/components/import/preview", response_model=ImportPreviewSchema)
    def preview_component_import(payload: ComponentFileSchema):
        """Analyse un fichier XML de composant sans rien modifier."""
        return ImportPreviewSchema.from_domain(component_exchange.preview_import(payload.xml_text))

    @router.post("/components/import", response_model=ImportResultSchema)
    def import_component(payload: ComponentImportSchema):
        """Importe un fichier XML de composant selon la politique choisie pour les éléments déjà présents."""
        return ImportResultSchema.from_domain(
            component_exchange.import_component(payload.xml_text, payload.conflict_policy)
        )

    # ------------------------------------------------------------------ fichiers GDX

    @router.get("/gdx/export")
    def export_gdx(run_id: str | None = None):
        """Télécharge un GDX avec tous les ensembles et paramètres (et, avec `run_id`, les sorties de ce calcul)."""
        return Response(
            content=gdx_exchange.export_study(run_id), media_type="application/octet-stream",
            headers={"Content-Disposition": 'attachment; filename="etude.gdx"'},
        )

    @router.post("/gdx/inspect", response_model=GdxInspectionSchema)
    def inspect_gdx(payload: GdxFileSchema):
        """Liste les ensembles, paramètres et variables d'un fichier GDX (rien n'est importé)."""
        return GdxInspectionSchema.from_domain(gdx_exchange.inspect_file(_decode_gdx(payload.gdx_base64)))

    @router.post("/gdx/model/preview", response_model=GdxPreviewSchema)
    def preview_gdx_model_import(payload: GdxPreviewRequestSchema):
        """Import de MODÈLE : valide la sélection (structure seulement) sans rien modifier."""
        return GdxPreviewSchema.from_domain(
            gdx_exchange.preview_model_import(_decode_gdx(payload.gdx_base64), payload.selection.to_domain())
        )

    @router.post("/gdx/model/import", response_model=GdxImportResultSchema)
    def import_gdx_model(payload: GdxModelImportRequestSchema):
        """Import de MODÈLE : déclare les ensembles, paramètres, sorties et composants choisis (aucune valeur)."""
        result = gdx_exchange.import_model(_decode_gdx(payload.gdx_base64), payload.selection.to_domain())
        return GdxImportResultSchema.from_domain(GdxImportResult(result, None))

    @router.post("/gdx/data/preview", response_model=GdxPreviewSchema)
    def preview_gdx_data_import(payload: GdxDataPreviewRequestSchema):
        """Import de DONNÉES : valide le chargement dans le modèle déjà déclaré, sans rien modifier."""
        return GdxPreviewSchema.from_domain(
            gdx_exchange.preview_data_import(_decode_gdx(payload.gdx_base64), payload.selection.to_domain())
        )

    @router.post("/gdx/data/import", response_model=GdxImportResultSchema)
    def import_gdx_data(payload: GdxDataImportRequestSchema):
        """Import de DONNÉES : remplit éléments d'ensembles, paramètres, séries temporelles et sorties déjà déclarés."""
        return GdxImportResultSchema.from_domain(
            gdx_exchange.import_data(_decode_gdx(payload.gdx_base64), payload.selection.to_domain(), payload.file_name)
        )

    # ------------------------------------------------------------------ scénarios

    @router.get("/scenarios", response_model=list[ScenarioSchema])
    def list_scenarios():
        """Liste les scénarios (résumés)."""
        return [ScenarioSchema.from_domain(scenario) for scenario in scenarios.list_scenarios()]

    @router.post("/scenarios", response_model=ScenarioSchema, status_code=201)
    def create_scenario(payload: ScenarioCreateSchema):
        """Enregistre les valeurs actuelles des paramètres comme nouveau scénario."""
        return ScenarioSchema.from_domain(scenarios.create_scenario(payload.label, payload.description))

    # Déclarée AVANT les routes à identifiant : « differences » ne doit pas être pris pour un identifiant de scénario.
    @router.get("/scenarios/differences", response_model=list[ParameterDifferenceSchema])
    def compare_scenarios(left: str, right: str):
        """Paramètres dont les valeurs diffèrent entre deux scénarios (ou « current » = valeurs actuelles)."""
        return [ParameterDifferenceSchema.from_domain(d) for d in scenarios.compare(left, right)]

    @router.put("/scenarios/{scenario_id}", response_model=ScenarioSchema)
    def update_scenario(scenario_id: str, payload: ScenarioUpdateSchema):
        """Renomme un scénario, ou remplace ses valeurs par les valeurs actuelles."""
        return ScenarioSchema.from_domain(
            scenarios.update_scenario(scenario_id, payload.label, payload.description, payload.capture_current))

    @router.post("/scenarios/{scenario_id}/duplicate", response_model=ScenarioSchema, status_code=201)
    def duplicate_scenario(scenario_id: str, payload: ScenarioDuplicateSchema):
        """Copie un scénario."""
        return ScenarioSchema.from_domain(scenarios.duplicate_scenario(scenario_id, payload.label))

    @router.post("/scenarios/{scenario_id}/apply", response_model=ScenarioApplyResultSchema)
    def apply_scenario(scenario_id: str):
        """Remplace les valeurs actuelles des paramètres par celles du scénario."""
        return ScenarioApplyResultSchema.from_domain(scenarios.apply_scenario(scenario_id))

    @router.delete("/scenarios/{scenario_id}", status_code=204)
    def delete_scenario(scenario_id: str):
        """Supprime un scénario."""
        scenarios.delete_scenario(scenario_id)

    # ------------------------------------------------------------------ projet complet (JSON)

    @router.get("/project/export")
    def export_project(include_values: bool = True, include_runs: bool = False):
        """Télécharge tout le projet (structure, courbes, valeurs et, en option, historique des calculs) en JSON."""
        return Response(
            content=project_exchange.export_project(include_values, include_runs),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="projet.guimodgms.json"'},
        )

    @router.post("/project/import/preview", response_model=ProjectPreviewSchema)
    def preview_project_import(payload: ProjectFileSchema):
        """Analyse un fichier de projet sans rien modifier."""
        return ProjectPreviewSchema.from_domain(project_exchange.preview_import(payload.project_text))

    @router.post("/project/import", response_model=ProjectCountsSchema)
    def import_project(payload: ProjectFileSchema):
        """Charge un fichier de projet : remplace tout le projet courant (tout ou rien)."""
        return ProjectCountsSchema.from_domain(project_exchange.import_project(payload.project_text))

    # ------------------------------------------------------------------ paramètres

    @router.post("/parameters", response_model=ParameterSchema, status_code=201)
    def create_parameter(payload: ParameterSchema):
        """Crée la définition d'un paramètre."""
        return ParameterSchema.from_domain(structure.create_parameter(payload.to_domain()))

    @router.put("/parameters/{parameter_name}", response_model=ParameterSchema)
    def update_parameter(parameter_name: str, payload: ParameterSchema):
        """Modifie la définition d'un paramètre."""
        _ensure_same_name(parameter_name, payload.name)
        return ParameterSchema.from_domain(structure.update_parameter(payload.to_domain()))

    @router.delete("/parameters/{parameter_name}", status_code=204)
    def delete_parameter(parameter_name: str):
        """Supprime un paramètre et ses valeurs."""
        structure.delete_parameter(parameter_name)

    @router.get("/parameters/{parameter_name}/values", response_model=ValuesResponseSchema)
    def read_parameter_values(parameter_name: str):
        """Renvoie les valeurs saisies d'un paramètre."""
        parameter, values = parameter_values.get_parameter_values(parameter_name)
        return ValuesResponseSchema.from_domain(parameter.name, parameter.dimension_set_names, values)

    @router.put("/parameters/{parameter_name}/values", response_model=ValuesResponseSchema)
    def replace_parameter_values(parameter_name: str, payload: ValuesPayloadSchema):
        """Remplace toutes les valeurs d'un paramètre."""
        parameter_values.replace_parameter_values(parameter_name, payload.to_domain())
        parameter, values = parameter_values.get_parameter_values(parameter_name)
        return ValuesResponseSchema.from_domain(parameter.name, parameter.dimension_set_names, values)

    @router.post("/parameters/{parameter_name}/values/import-csv", response_model=ValuesResponseSchema)
    def import_parameter_values_from_csv(parameter_name: str, payload: CsvImportSchema):
        """Importe les valeurs d'un paramètre depuis un texte CSV."""
        parameter_values.import_parameter_values_from_csv(parameter_name, payload.csv_text)
        parameter, values = parameter_values.get_parameter_values(parameter_name)
        return ValuesResponseSchema.from_domain(parameter.name, parameter.dimension_set_names, values)

    # ------------------------------------------------------------------ sorties

    @router.post("/outputs", response_model=OutputSchema, status_code=201)
    def create_output(payload: OutputSchema):
        """Déclare une sortie à récupérer."""
        return OutputSchema.from_domain(structure.create_output(payload.to_domain()))

    @router.put("/outputs/{output_name}", response_model=OutputSchema)
    def update_output(output_name: str, payload: OutputSchema):
        """Modifie la déclaration d'une sortie."""
        _ensure_same_name(output_name, payload.name)
        return OutputSchema.from_domain(structure.update_output(payload.to_domain()))

    @router.delete("/outputs/{output_name}", status_code=204)
    def delete_output(output_name: str):
        """Supprime la déclaration d'une sortie."""
        structure.delete_output(output_name)

    # ------------------------------------------------------------------ courbes personnalisées

    @router.post("/curves", response_model=CurveSchema, status_code=201)
    def create_curve(payload: CurveSchema):
        """Crée une courbe personnalisée (identifiant généré)."""
        return CurveSchema.from_domain(structure.create_curve(payload.to_domain()))

    @router.put("/curves/{curve_id}", response_model=CurveSchema)
    def update_curve(curve_id: str, payload: CurveSchema):
        """Remplace la définition d'une courbe."""
        _ensure_same_name(curve_id, payload.curve_id)
        return CurveSchema.from_domain(structure.update_curve(payload.to_domain()))

    @router.delete("/curves/{curve_id}", status_code=204)
    def delete_curve(curve_id: str):
        """Supprime une courbe."""
        structure.delete_curve(curve_id)

    # ------------------------------------------------------------------ calculs

    @router.get("/run-settings", response_model=RunSettingsSchema)
    def read_run_settings():
        """Renvoie les réglages d'exécution."""
        return RunSettingsSchema.from_domain(runs.get_run_settings())

    @router.put("/run-settings", response_model=RunSettingsSchema)
    def update_run_settings(payload: RunSettingsSchema):
        """Enregistre les réglages d'exécution."""
        return RunSettingsSchema.from_domain(runs.update_run_settings(payload.to_domain()))

    @router.get("/model-input-preview", response_model=ModelInputPreviewSchema)
    def preview_model_input():
        """Aperçu du fichier d'entrée GAMS généré à partir des valeurs actuelles."""
        return ModelInputPreviewSchema(text=runs.preview_model_input())

    @router.post("/runs", response_model=RunSchema, status_code=202)
    def start_run(payload: StartRunSchema):
        """Lance un calcul en arrière-plan ; consulter ensuite GET /runs/{id} pour suivre son statut."""
        return RunSchema.from_domain(runs.start_run(payload.label, payload.scenario_id))

    @router.get("/runs", response_model=list[RunSchema])
    def list_runs():
        """Historique des calculs, du plus récent au plus ancien."""
        return [RunSchema.from_domain(run) for run in runs.list_runs()]

    @router.get("/runs/{run_id}", response_model=RunSchema)
    def read_run(run_id: str):
        """Détail et statut d'un calcul."""
        return RunSchema.from_domain(runs.get_run(run_id))

    @router.delete("/runs/{run_id}", status_code=204)
    def delete_run(run_id: str):
        """Supprime un calcul et ses résultats."""
        runs.delete_run(run_id)

    @router.get("/runs/{run_id}/outputs")
    def list_run_outputs(run_id: str) -> list[str]:
        """Noms des sorties disponibles pour un calcul."""
        return runs.list_run_output_names(run_id)

    @router.get("/runs/{run_id}/outputs/{output_name}", response_model=ValuesResponseSchema)
    def read_run_output_values(run_id: str, output_name: str):
        """Valeurs d'une sortie pour un calcul. Les dimensions viennent de la déclaration de la sortie."""
        output_definition, values = runs.get_run_output_values(run_id, output_name)
        dimension_set_names = output_definition.dimension_set_names if output_definition else ()
        return ValuesResponseSchema.from_domain(output_name, dimension_set_names, values)

    return router


def _decode_gdx(gdx_base64: str) -> bytes:
    """Décode le fichier GDX reçu en base64 ; un contenu invalide est signalé comme une erreur de validation."""
    try:
        return base64.b64decode(gdx_base64, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValidationFailure("Le contenu du fichier GDX n'est pas un base64 valide.") from error


def _ensure_same_name(name_in_path: str, name_in_body: str) -> None:
    """Refuse une requête dont le nom dans l'URL diffère du nom dans le corps (le nom est l'identifiant)."""
    if name_in_path != name_in_body:
        raise ValidationFailure("Le nom dans l'URL doit être identique au nom dans le corps de la requête.")

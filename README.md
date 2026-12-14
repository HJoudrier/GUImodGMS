# GUImodGMS

Interface web pour **visualiser et éditer les paramètres, séries temporelles et résultats d'un modèle GAMS existant**.

- **Ensembles** (temps, unités, sous-ensembles…) définis dans l'application, jamais en dur.
- **Paramètres** : scalaires, par élément d'un ensemble, séries temporelles ou tableaux multi-dimensions, avec unité, valeur par défaut, import CSV.
- **Composants** : regroupement de paramètres et de sorties qui agissent sur un même périmètre (simple organisation de l'interface ; n'importe quel découpage convient).
- **Sorties** : déclarées par composant, relues après chaque calcul et tracées.
- **Calculs** : lancés en arrière-plan, historique conservé, comparaison possible entre calculs via le sélecteur.

## Lancer l'application

Aucune compilation ni `npm install` : l'interface est du HTML, CSS et JavaScript pur, servi tel quel par le backend Python.

Une commande par ligne (compatible PowerShell, cmd, bash) :

```bash
cd backend
pip install -e ".[dev]"
python -m guimodgms.main
```

Puis ouvrir <http://127.0.0.1:8000>. Sous Windows, si `python` n'est pas reconnu, utiliser `py` à la place.

> **N'ouvrez pas `frontend/index.html` en double-cliquant dessus** (adresse `file://…`) : les navigateurs refusent alors de charger les modules JavaScript et l'API est injoignable. Passez toujours par le serveur : <http://127.0.0.1:8000>. Si le démarrage échoue, un message explique la cause au lieu d'une page blanche ; la console du navigateur (F12) donne le détail.

**Guide d'installation et documentation** : la page `frontend/guide.html` (lien « Aide et documentation » dans l'application, ou <http://127.0.0.1:8000/guide.html>) reprend l'installation, le démarrage, le dépannage et la documentation d'usage. Elle fonctionne **même sans backend** (on peut l'ouvrir directement depuis le dossier `frontend/`). Quand le backend s'arrête, l'application affiche d'elle-même comment le lancer et se reconnecte dès qu'il répond.

Au premier lancement, une étude de démonstration (PV + 2 batteries + réseau, 72 pas horaires) est créée.
`GUIMODGMS_SEED_DEMO=0` désactive ce comportement ; `GUIMODGMS_DATA_DIR` change le dossier des données (défaut `./data`) ; `GUIMODGMS_FRONTEND_DIR` change le dossier de l'interface.

Développement : `uvicorn guimodgms.main:create_app --factory --reload` ; il suffit ensuite de recharger la page après une modification des fichiers de `frontend/`.

Tests : depuis `backend/`, `pytest` ; depuis `frontend/`, `npm test` (runner natif de Node ≥ 20, aucune dépendance à installer).

## Brancher votre modèle GAMS

Dans l'onglet **Calculs**, choisir le mode « GAMS » et renseigner le chemin du `.gms`. Ajouter **une seule fois** au modèle :

```gams
$if not set interface_data    $abort "interface_data non défini"
$include "%interface_data%"     * ensembles et paramètres envoyés par l'interface
* ... votre modèle existant ...
execute_unload "%interface_results%", sortie_1, sortie_2;
```

Les noms des ensembles, paramètres et sorties dans l'interface doivent être **identiques** aux symboles GAMS.
Les sorties sont relues avec `gdxdump ... format=csv` (colonne `Val` pour un paramètre, `Level` pour une variable).

> **Non testé avec un vrai GAMS** : aucune licence n'était disponible pendant le développement. L'adaptateur `GamsCommandLineRunner` est testé avec un lanceur de processus simulé ; le premier essai réel peut demander des ajustements (voir le journal d'exécution dans l'interface).
> Le mode « Démonstration » est une règle de dispatch gloutonne, **pas** une optimisation.

## Enregistrer et charger des composants (XML)

Un composant (ses paramètres, ses sorties et les ensembles dont ils dépendent) peut être enregistré dans un fichier XML, puis chargé dans la même étude ou dans une autre.

- **Exporter** : page du composant → « Exporter (XML) ». On choisit d'inclure ou non les valeurs saisies. Les ensembles parents des sous-ensembles sont emportés automatiquement.
- **Importer** : vue d'ensemble → « Importer un composant (XML) ». Un **aperçu** indique pour chaque élément s'il est *nouveau*, *identique*, *différent* ou en *conflit* ; rien n'est écrit avant votre confirmation.
  - Éléments déjà présents mais différents : **conserver l'existant** (défaut) ou **remplacer par le fichier**.
  - Un nom déjà pris par un autre type de symbole (par exemple une sortie du fichier qui porte le nom d'un ensemble de l'étude) bloque l'import.
  - Remplacer un paramètre ou une sortie qui a d'autres dimensions est refusé (supprimez-le d'abord) ; retirer des éléments d'un ensemble supprime les valeurs qui les utilisaient.
  - Tout est vérifié avant la première écriture : un fichier refusé ne laisse pas d'import à moitié fait.
- Le fichier est refusé s'il contient un `DOCTYPE` ou une `ENTITY` (protection contre les fichiers piégés).

Exemple de fichier :

```xml
<?xml version="1.0" encoding="UTF-8"?>
<guimodgms-component version="1" includes-values="true">
  <component name="battery" label="Stockage" color="#22C55E"><description>Batteries</description></component>
  <sets>
    <set name="bess_units" label="Batteries" time-axis="false">
      <elements><element>BESS_1</element><element>BESS_2</element></elements>
    </set>
  </sets>
  <parameters>
    <parameter name="bess_power_max" label="Puissance max" unit="kW" default="">
      <dimensions><dimension set="bess_units"/></dimensions>
      <values><value index="BESS_1">40</value></values>
    </parameter>
  </parameters>
  <outputs>
    <output name="bess_soc" label="Énergie stockée" unit="kWh">
      <dimensions><dimension set="bess_units"/></dimensions>
    </output>
  </outputs>
</guimodgms-component>
```

API : `GET /api/components/{nom}/export?include_values=true`, `POST /api/components/import/preview` et `POST /api/components/import` (`xml_text`, `conflict_policy` = `keep_existing` | `overwrite`).

## Sous-composants (facultatifs)

Un composant peut avoir un **composant parent** : c'est facultatif, un composant sans parent reste de premier niveau.
- Créer : page d'un composant → « Ajouter un sous-composant », ou le champ « Composant parent » du dialogue de composant.
- La vue d'ensemble n'affiche que les composants de premier niveau (avec le nombre de sous-composants) ; la barre latérale montre l'arbre.
- Supprimer un composant fait remonter ses sous-composants d'un niveau ; les boucles sont refusées.
- L'export XML d'un composant emporte ses sous-composants (avec leurs paramètres et sorties).

## Courbes personnalisées (onglet « Courbes » d'un composant)

Chaque composant a un onglet **Courbes** : on y trace librement des paramètres et des sorties, sans rien coder.

- **Courbe 2D** : une ou plusieurs grandeurs (paramètres ou sorties du calcul choisi) en fonction d'**un axe**, qui est soit un ensemble (le temps, les unités…), soit **les valeurs d'une autre grandeur** (ex. consommation en fonction du prix). Chaque grandeur peut avoir son propre type de tracé (courbes mixtes) et son axe d'ordonnées (gauche ou droite pour deux échelles).
- **Surface** : une grandeur en fonction de **deux axes** (deux ensembles, deux autres grandeurs, ou un mélange).
- **Types de tracé** : courbe, courbe lissée, escalier (valeur tenue après / avant / centré), aire, aire empilée, histogramme, histogramme empilé, nuage de points ; pour les surfaces : surface 3D, carte de chaleur, barres 3D, nuage 3D. Le type se change à tout moment depuis la carte de la courbe.
- **Dimensions** : pour chaque dimension d'une grandeur qui n'est pas sur un axe, on choisit : *une courbe par élément*, *somme*, *moyenne* ou *un élément fixe*. Les dimensions que les axes consomment sont parcourues automatiquement (une grandeur sur l'axe d'une autre est jointe par les ensembles communs).
- Un aperçu en direct accompagne l'édition ; chaque courbe a un tableau de lecture. Une courbe peut mélanger des grandeurs de n'importe quel composant ; les valeurs de sortie viennent du calcul sélectionné en haut de l'onglet.
- Les courbes sont enregistrées dans l'étude (SQLite). Supprimer un paramètre, une sortie ou un ensemble encore tracé est refusé (message listant les courbes) ; supprimer un composant détache ses courbes. Elles ne sont pas incluses dans l'export XML d'un composant.
- Les graphiques 3D utilisent WebGL (`vendor/echarts-gl.min.js`, chargé à la demande) ; sans WebGL, la surface est affichée en carte de chaleur.
- API : `POST /api/curves`, `PUT /api/curves/{id}`, `DELETE /api/curves/{id}` ; la liste est dans `GET /api/study` (`curves`).

## Fichiers GDX (lire ou produire)

Les deux opérations sont indépendantes, depuis la vue d'ensemble. Il faut la bibliothèque GAMS Transfer :

```
py -m pip install -e ".[gdx]"
```

Elle ne demande pas de licence GAMS, seulement un dossier système GAMS (celui de l'exécutable des réglages de calcul, ou de `gams` dans le PATH). Sans GAMS installé : `py -m pip install gamspy_base`.

- **Exporter en GDX** : tous les ensembles (sous-ensembles compris, déclarés avec leur parent) et tous les paramètres avec leurs valeurs saisies. On peut ajouter les sorties d'un calcul : elles sont écrites comme variables (valeur « level »).
Deux imports distincts, chacun avec un aperçu avant écriture :

- **Importer un modèle (GDX)** : *quels champs apparaissent dans le modèle*. Le fichier est lu pour **lister** ses ensembles, paramètres et variables ; vous cochez ce qui doit être **déclaré**, choisissez pour chaque symbole son **rôle** (paramètre d'entrée ou sortie) et son **composant** d'accueil (existant, ou créé dans le dialogue, sous-composant possible). **Aucune valeur n'est chargée** : les ensembles sont créés vides (ceux déjà déclarés gardent leurs éléments), sauf si vous cochez « Reprendre aussi les éléments des ensembles ».
- **Importer des données (GDX)** : *remplir ce que le modèle déclare*. Vous cochez les ensembles (éléments, ou n-uplets) et les paramètres, séries temporelles et sorties à charger ; seuls les symboles déjà déclarés sont acceptés (sinon : « importez d'abord le modèle ») et la structure n'est jamais modifiée. Les ensembles dont dépendent les symboles cochés sont cochés avec eux. Deux options : éléments des ensembles (**ajouter** à l'existant ou **remplacer**) et valeurs des paramètres (**remplacer** ou **compléter**). Les valeurs d'une sortie vont dans un calcul « Import GDX » (page Calculs).

Détails de l'import de modèle :
  - **Filtres** : la liste des paramètres et variables se filtre par texte (nom ou description), par **ensemble sur lequel le symbole est défini** (avec le nombre de symboles par ensemble, et « scalaires ») et par nature. « Cocher les symboles affichés » et « Appliquer aux symboles cochés affichés » n'agissent que sur les lignes visibles : filtrez par ensemble (ex. `b`), cochez, choisissez le composant puis appliquez, pour regrouper d'un coup toutes les grandeurs d'un même ensemble.
  - Les ensembles dont dépendent les symboles choisis (et leurs parents) sont ajoutés automatiquement.
  - Un paramètre dont un domaine n'est pas typé (`*`) demande l'ensemble à utiliser : un ensemble existant, ou un nouveau nom (créé à partir des éléments du fichier).
  - Une variable déclarée comme « sortie » reçoit ses valeurs avec l'import de données.
  - Même politique de conflit que pour le XML : « conserver l'existant » (défaut) ou « remplacer ».
  - **Ensemble universel** : un ensemble sans parent est défini sur l'univers (`*` en GAMS). Si le domaine déclaré dans le fichier est l'ensemble lui-même, fait partie d'un cycle, ou est introuvable, l'ensemble est automatiquement défini sur l'univers (signalé dans la liste et l'aperçu) ; la colonne « Univers » permet aussi de le forcer pour n'importe quel ensemble. Les domaines déclarés par un alias (`alias(i,ai)`) sont ramenés à l'ensemble visé.
  - **Ensembles multidimensionnels** (ex. `Set map(i,j)`) : importés comme des ensembles à plusieurs dimensions (liste de n-uplets) ; chaque dimension doit être un ensemble simple (existant, du fichier, ou déduit des éléments pour un domaine `*`). Ils se créent aussi à la main (« Nouvel ensemble » → type multidimensionnel) et s'exportent en GDX. Ils ne peuvent pas servir de dimension à un paramètre ni de parent ; ils ne sont pas inclus dans l'export XML d'un composant.
  - Non importés (listés avec la raison) : équations, ensembles sans dimension. Les valeurs spéciales (`inf`, `NaN`) sont refusées ; les éléments d'ensemble contenant `.` `,` `/` ou des guillemets aussi.
- API : `GET /api/gdx/export?run_id=`, `POST /api/gdx/inspect`, `POST /api/gdx/model/preview`, `POST /api/gdx/model/import` (structure, option `include_set_elements`), `POST /api/gdx/data/preview`, `POST /api/gdx/data/import` (valeurs ; `set_names`, `symbol_names`, `elements_policy`, `values_policy`, `file_name`). Fichier en base64 dans `gdx_base64`.

## Scénarios et comparaison de calculs

Un **scénario** est un jeu complet de valeurs de paramètres, nommé (page « Scénarios »).

- **Enregistrer les valeurs actuelles** crée un scénario ; on peut ensuite le renommer, le dupliquer, le mettre à jour depuis les valeurs actuelles, l'**appliquer** (remplace les valeurs actuelles de tous les paramètres, après confirmation) ou le supprimer.
- **Lancer un calcul avec un scénario** (page Scénarios, ou « Valeurs utilisées » dans la page Calculs) : le calcul utilise les valeurs du scénario **sans toucher aux valeurs actuelles**. Le calcul garde le nom du scénario, même si celui-ci est supprimé ensuite.
- **Comparer deux scénarios** (ou un scénario et les valeurs actuelles) : liste des paramètres dont les valeurs diffèrent (modifiées, ajoutées, retirées, exemples).
- Un scénario est vérifié contre la structure actuelle avant d'être appliqué ou lancé : si un ensemble a changé (élément supprimé…), l'opération est refusée avec le paramètre en cause. Un paramètre supprimé depuis est simplement ignoré.

La page **Comparaison** (`/compare?runs=a,b,c`, ou « Comparer la sélection » dans l'historique des calculs) met jusqu'à 6 calculs côte à côte ; le premier est la référence :
- **valeurs d'entrée qui diffèrent** entre les scénarios des calculs (seulement pour les calculs lancés avec un scénario : sinon les entrées ne sont pas conservées) ;
- **indicateurs** (sorties sans dimension) en colonnes, avec écart absolu et en % par rapport à la référence ;
- **sorties à dimensions** superposées (une courbe par calcul), avec choix du traitement des autres dimensions (somme, moyenne ou un élément), du type de tracé, et un mode **écart avec la référence**.

Dans l'onglet « Courbes » d'un composant, « Comparer des calculs » superpose de la même façon les **sorties** de toutes les courbes personnalisées (les paramètres ne sont tracés qu'une fois), avec l'option écart.

Les scénarios sont inclus dans le fichier de projet (avec « Inclure les valeurs saisies »). API : `GET/POST /api/scenarios`, `PUT/DELETE /api/scenarios/{id}`, `POST /api/scenarios/{id}/duplicate|apply`, `GET /api/scenarios/differences?left=&right=` (`current` = valeurs actuelles), `POST /api/runs` avec `scenario_id`.

## Enregistrer et charger tout un projet

Depuis la vue d'ensemble : **Enregistrer le projet** télécharge un seul fichier `projet.guimodgms.json` ; **Charger un projet** le relit (ici ou sur un autre poste).

- **Contenu** : ensembles (multidimensionnels compris), composants et sous-composants, paramètres, sorties, courbes, et, au choix, les valeurs saisies (scénarios compris) et l'historique des calculs terminés avec leurs résultats (le fichier peut alors devenir volumineux).
- **Non inclus** : les réglages de calcul (chemins de GAMS et du modèle, propres à chaque poste) et les dossiers de travail des calculs GAMS (`runs/`).
- **Charger remplace tout le projet courant.** Un aperçu montre le contenu du fichier et ce qui sera remplacé ; rien n'est écrit avant confirmation. Le fichier est entièrement validé (noms, parents, dimensions, valeurs, courbes) puis écrit dans une seule transaction : un fichier invalide ne modifie jamais le projet. Le chargement est refusé tant qu'un calcul est en cours.
- API : `GET /api/project/export?include_values=&include_runs=`, `POST /api/project/import/preview`, `POST /api/project/import` (texte du fichier dans `project_text`).

## Architecture hexagonale (backend)

```
backend/src/guimodgms/
  domain/          entités et règles de validation (aucune dépendance externe)
  application/
    ports/         interfaces : dépôts, exécuteur de calcul, rendu du fichier d'entrée, sérialisation d'un composant, fichiers GDX
    use_cases/     structure de l'étude, valeurs des paramètres, calculs, export/import de composants (XML), de GDX et de projets complets (JSON)
  adapters/
    inbound/http/  API REST FastAPI (+ service de l'interface compilée)
    outbound/      persistence (SQLite), gams (CLI + fichier .inc), demo (simulation), xml (fichier de composant), project_file (fichier de projet JSON), gdx (GAMS Transfer)
  bootstrap.py     racine de composition : seul endroit qui relie ports et adaptateurs
```

## Interface (frontend/)

```
frontend/
  index.html          page unique ; le routage utilise l'API History (liens /components/…, /runs/…)
  css/styles.css      jetons de design clair/sombre + composants
  js/
    app.js            point d'entrée          router.js   routeur minimal
    api.js            client HTTP             state.js    structure de l'étude en mémoire
    chartModel.js     valeurs indexées → courbe / barres / tableau (logique pure, testée)
    curveModel.js     courbes personnalisées : traitement des dimensions et évaluation (logique pure, testée)
    components/       dialogues, graphiques, grille éditable, cartes
    pages/            vue d'ensemble, ensembles, composant, calculs, résultats
  vendor/echarts.min.js   graphiques (Apache-2.0), embarqué : fonctionne hors ligne
  vendor/echarts-gl.min.js   rendu 3D des surfaces (Apache-2.0), chargé à la demande
  fonts/              Fira Sans / Fira Code (SIL OFL)
```

Les éléments du DOM sont construits avec une petite fonction `h()` qui n'insère jamais de texte via `innerHTML` (pas d'injection). Les icônes sont des SVG Lucide (ISC) en ligne.

Design visuel : `design-system/guimodgms/MASTER.md` (généré avec le skill ui-ux-pro-max : Fira Sans / Fira Code, thèmes sombre et clair).

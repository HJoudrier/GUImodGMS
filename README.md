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

## Architecture hexagonale (backend)

```
backend/src/guimodgms/
  domain/          entités et règles de validation (aucune dépendance externe)
  application/
    ports/         interfaces : dépôts, exécuteur de calcul, rendu du fichier d'entrée
    use_cases/     structure de l'étude, valeurs des paramètres, calculs
  adapters/
    inbound/http/  API REST FastAPI (+ service de l'interface compilée)
    outbound/      persistence (SQLite), gams (CLI + fichier .inc), demo (simulation)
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
    components/       dialogues, graphiques, grille éditable, cartes
    pages/            vue d'ensemble, ensembles, composant, calculs, résultats
  vendor/echarts.min.js   graphiques (Apache-2.0), embarqué : fonctionne hors ligne
  fonts/              Fira Sans / Fira Code (SIL OFL)
```

Les éléments du DOM sont construits avec une petite fonction `h()` qui n'insère jamais de texte via `innerHTML` (pas d'injection). Les icônes sont des SVG Lucide (ISC) en ligne.

Design visuel : `design-system/guimodgms/MASTER.md` (généré avec le skill ui-ux-pro-max : Fira Sans / Fira Code, thèmes sombre et clair).

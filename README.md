# Run Navigator

Browse every run of an experiment as a grid of **runs × figures**, with each run's key metadata beside it, group runs into **stacks**, browse investigations in **Explore**, and see experiment-wide **overview** figures. Run Navigator is a single HTML file: no build step, no server-side code, no dependencies.

It is the viewer half of an agentic analysis workflow developed at LCLS (SLAC): an agent (for example opencode or Claude with smalldata and reducescat skills) processes every run into a standard set of figures plus a small `runNNN.json`, and Run Navigator shows them during the beamtime.

**Live demo:** `https://stjernefrugt.github.io/Run_Navigator/` (150 simulated runs, about 1,000 figures; see [Demo data](#demo-data)).

## Features

- **Runs tab:** runs × figures grid with lazy loading, adjustable size (double-click *Size* to fit), transpose, full-size view with arrow-key navigation.
- **Search and filters:** comma-separated terms on run info, e.g. `Scan=lxt_fast, Temp<10, 100-150, /regex/`; saved selections; hide or isolate runs and figures.
- **Stacks tab:** named groups of runs saved as `stackNN.json` (name, comments, analysis keywords, runs and their run info). One row per stack, click a title to expand it, ✎ to edit and resave. Folders of stacked figures open full screen, with any `.json` in them listed as key/value pairs.
- **Explore tab** shows one card per investigation, newest first. Open a card to inspect its figures. Put notes in a Markdown file or use a JSON file with a `description` field.
- **Overview tab:** experiment-wide figures, one row per subfolder.
- **? tab:** the folder rules, what was detected in the opened folder, and any unrecognized or ignored files.
- **Folder detection:** finds `figures/`, `stacks/`, `explore/` and `overview/` (any capitalization) in several layouts; opening the experiment folder ignores raw data, notebooks and other folders next to `figures/`.

## Quick start

| Where | How | Read | Save stacks |
|---|---|---|---|
| Local folder, Chrome or Edge | open `run_navigator.html`, click **Open folder…** | ✓ | ✓ into the folder, auto-refresh |
| Local folder, Firefox or Safari | same | ✓ | as a download |
| Jupyter (e.g. S3DF) | open the page through Jupyter (`/files/…` address) | ✓ | ✓ through the Jupyter API |
| Any web server, GitHub Pages | `python make_manifest.py <folder>`, then open `run_navigator.html?folder=<folder>/` | ✓ | as a download |

A served page opens the folder given as `?folder=…`, else a `figures/` folder next to the page, else the page's own folder. You can also set `DEFAULT_FOLDER` near the top of the script.

## Folder layout

```
<experiment>/                 open this folder (or figures/)
├─ raw/, notebooks/, …        ignored when a figures/ folder is present
├─ figures/                   runs: one folder per run, or files named run<NNN>_<FF>_<name>.png
│  ├─ run001_01_Total_Scat_1D.png
│  ├─ run001.json             run info: {"Scan": "lxt_fast", "Temp": "20C", "n_evt": "35k"}
│  └─ Water_15C/              sample folder shown as a row of stacked data
├─ stacks/
│  ├─ stack01.json            {"name", "comments", "analysis", "runs": "run001, run002", …}
│  └─ stack01/                stacked figures shown with stack01
├─ explore/
│  └─ delay_scan/             one investigation in the Explore tab
│     ├─ fit.png
│     └─ notes.md
└─ overview/                  experiment-wide figures; each subfolder is its own row
```

`figures/figures/`, `figures/stacks/`, `figures/explore/` and `figures/overview/` (everything inside one `figures/` folder) work too. Runs are the folders or file prefixes that share the most common numbered name (`run###`).

The **?** tab illustrates both Explore layouts. The Stacks tab also reads run lists in JSON files from other analysis tools, including numeric run IDs such as `[24, 25]`.

## Serving on a web server

Browsers cannot list folders on a static server, so the viewer reads a `manifest.json`:

```bash
python make_manifest.py demo/xcs_demo            # once
python make_manifest.py /path/to/experiment --watch 30   # keep it current during a beamtime
```

Then open `run_navigator.html?folder=demo/xcs_demo/`. The manifest is rewritten in one step, so the page never sees a half-written file.

## Demo data

`demo/xcs_demo/` is **simulated**: no real beamtime data. `tools/make_demo.py` generates light SVG figures (about 4 kB each, heatmaps embedded as tiny PNGs) that mimic the standard per-run figures of a solution-scattering pump-probe experiment: total scattering S(Q), detector image, angular profile, jet stability, ΔS(delay,Q) maps with SVD amplitudes, Gaussian overlap fits and delay sampling. It also writes run info, four stacks with stacked figures, overview figures and the manifest.

```bash
python tools/make_demo.py                       # 150 runs, about 7 MB
python tools/make_demo.py --runs 500 --out demo/big   # stress test
```

## Publishing the demo with GitHub Pages

1. Push this repository to GitHub.
2. *Settings → Pages → Build and deployment*: source **Deploy from a branch**, branch `main`, folder `/ (root)`.
3. Open `https://<your-user>.github.io/<repo>/`. `index.html` forwards to the viewer with the demo folder. The `.nojekyll` file makes Pages serve every file as is.

## Browser support and limits

- Chrome and Edge give the full feature set for local folders. Firefox and Safari read local folders and all served folders, but save stacks as downloads unless the page is served through Jupyter.
- Settings, saved selections and unsaved stack edits are kept in the browser's local storage, per folder **name**: open the experiment folder (a unique name) rather than many folders that are all called `figures`.
- Images load as they scroll into view; there are no thumbnails yet, so very large PNGs and more than about 20,000 grid cells get slow.

## Repository contents

| Path | What |
|---|---|
| `run_navigator.html` | the viewer (current version) |
| `index.html` | GitHub Pages landing page, opens the demo |
| `make_manifest.py` | writes `manifest.json` for static servers |
| `tools/make_demo.py` | generates the simulated demo experiment |
| `demo/xcs_demo/` | the generated demo |
| `legacy/run_viewer.html` | earlier full viewer (single grid, stacks bar) |
| `legacy/gridview_basic.html` | minimal grid viewer: open a folder, filter, view |

## License

MIT, see [LICENSE](LICENSE).

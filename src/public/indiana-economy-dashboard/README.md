# Indiana Economy Dashboard — standalone native interface test

This is a Stage 3 local test build, not the website integration. It preserves the supplied dashboard's Python model, callback, layout and data files; a React adapter renders the components and forwards their events to a Pyodide worker. The initial dashboard layout and figures are generated from the original Python source in `snapshot.json`, independently of worker initialization.

## Run locally

1. Extract this ZIP into its own folder.
2. Open PowerShell or Command Prompt in that folder (the folder containing `index.html`).
3. Run `python -m http.server 8001`.
4. Open http://localhost:8001 in Chrome. Keep the terminal open.

No new local Python or npm packages are needed to run the static test. Internet access is needed for the tested Pyodide 0.29.3 runtime and scientific packages, OpenPyXL and Plotly's geographic base-map resources. If you click an interactive control before the worker is ready, its callback waits for initialization; navigation between variable pages and published statewide figures are independent of that initialization. A small progress indicator appears while an interaction is pending. Do not run the original `app.py` in the `python` folder for this test.

## Test scope

Compare the seven pages to the existing dashboard. In particular, try the annual scenario inputs and reset buttons, county map/search/reset, Nonfarm Employment horizon and input format, editing cells, drag-to-copy and generating a forecast comparison. The local test uses the original BIC-only Nonfarm Employment interface, even though the feasibility benchmark also tested other model specifications.

## Files

- `index.html`, `dashboard.js`, `native.css`: standalone React interface and replacement control primitives. `style.css` is the original stylesheet.
- `snapshot.json`: initial layout, baseline figures, tables and callback signatures produced from the original Python files.
- `worker.js`, `manifest.json`: runtime and original-source loading.
- `python/`: original Python layout, data, model and callback files. The `dash` subdirectory, `browser_bridge.py`, and `build_snapshot.py` are new adapters/build code; they are not econometric models.
- `vendor/`: local React and Plotly.js browser bundles, and Python Plotly 6.5.2 / Narwhals 2.21.2 libraries (with package metadata and license files). These avoid downloading the visualization packages on each test.

Original forecasting files and datasets are unchanged. The stand-alone test uses bundled React 16; final integration would use the website's existing React dependency. The dropdown and spreadsheet control primitives are reimplemented; pixel-level equivalence is not yet verified. The original Python callbacks handle scenario validation, forecasts, table/figure generation, county interactions and editing logic. Navigation and geography panel visibility are handled locally in React. New layout/initial-data changes require regenerating `snapshot.json` using `python/build_snapshot.py` from the `python` directory with scientific dependencies installed; updates to the worker's Python files are read directly via `manifest.json`.

## Verification and limits

- All seven initial page layouts and baseline figures generated successfully with native Python.
- Native Python bridge smoke tests passed for all four scenario models, three annual scenario resets, county selection/map/chart for all four county-enabled variables, and Nonfarm Employment drag-to-fill logic.
- Both JS files pass Node syntax checks.
- Existing standalone Pyodide benchmark passed all eight numerical tests, but this new full worker and React UI have not been exercised end-to-end in a browser. Local Chromium navigation was blocked by the execution environment, and external package downloads were unavailable. Visual parity, map rendering and actual browser callback behavior must be validated in the local test.
- No changes have been made to the EML website repository or deployment.

## Change

Sketchers can draw polynomial splines through fit points, change their degree and continuity, and edit their derivative handles. They can also convert existing splines, split curves at fit points, or join those curves.

Refs #27765

Changes a default: no

The handbook walkthrough and a caller-selected degree for `sketch.spline.fit_point_5` remain on the issue todo list.

Units: none. These new 2D fit-point curve APIs have no B-rep golden unit; the solver, sketch and UI tests cover them.
In scope: polynomial fit-point spline construction, projection, hit testing, derivative handles, sketch commands and menu integration.
Expected edits: `solidcore` curve APIs, kernel adapters, sketch model, engine commands and the sketch UI.
Evidence: 14 fit-point solver tests, 63 sketch tests, 190 UI scenarios, and web-offline scenarios passed.
Related PRs / dependencies: none.
Available follow-ups: add the handbook walkthrough and allow `sketch.spline.fit_point_5` to take a caller-selected degree.
Status / blockers / next step: the full Windows CI run did not finish green. The remaining STEP export byte test also fails on the exact `upstream/main` commit `3f906de606` with the same four fixture hashes.

## Validation

- `cargo xtask fast --base upstream/main --no-tests`: passed. Formatting, assets, lists, layering, Clippy and wasm checks passed; tests were skipped in this final fast run.
- `cargo xtask ci --base upstream/main`: the initial run also failed in xtask, control and io under this Windows/sandbox setup. Focused reruns of those tests passed. The STEP export byte test still fails with four fixture hashes.
- The STEP export byte test fails on exact `upstream/main` commit `3f906de606` with the same hashes.
- Spline-focused tests, UI scenarios (190), web-offline scenarios, CLI integration and app tests passed.

Supports non-uniform parameterization for use with imported, converted, or agentically-created splines.
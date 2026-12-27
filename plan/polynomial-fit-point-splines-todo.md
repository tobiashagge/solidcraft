# Polynomial fit-point spline follow-ups

## Handbook walkthrough

- [ ] Add a polynomial fit-point spline section to the [sketching guide](../docs/book/src/guide/sketching.md). Distinguish it from the legacy cubic fit-point spline and the control-point spline. Show how to click fit points, drag from a fit point to set its tangent, and right-click to finish.
- [ ] Explain how degree and minimum continuity determine which derivative handles can be edited and which the solver computes. Cover tangent and acceleration handles and show the supported continuity ranges for degrees 3, 5, 7, and 9.
- [ ] Explain the two conversions. Use `sketch.spline.convert_to_fit_point` for an eligible control-point spline and `sketch.spline.convert_to_polynomial` for a legacy open cubic fit-point spline. Explain which conversions preserve shape and when a conversion can return several curve IDs.
- [ ] Show how to split at an interior fit point and join at a shared endpoint. Explain which curve ID the split retains and use the returned IDs in subsequent steps.
- [ ] Include a JSON example that creates a spline, uses the returned curve ID, changes its degree and continuity, and adjusts a zero-based span's parameter interval. Explain the distinction between handle-tip coordinates passed to creation and the grouped handle IDs returned by `sketch.spline.handles`. Document `sketch.drag`'s optional `fixed` point IDs alongside the example.
- [ ] Replay the example and preview the handbook with `cargo xtask book`. Link the walkthrough from the command reference using the [command guide workflow](../docs/book/src/dev/command-guides.md).

## Degree-selectable API creation

- [ ] Extend `sketch.spline.fit_point_5` to create polynomial fit-point splines at a caller-selected degree. Keep degree five as the default when `degree` is omitted so existing calls keep their behavior. Higher degree splines should retain the same initial geometry as degree three splines. Call the new command `sketch.spline.fit_point_poly`.
- [ ] Define the supported degree range in the input schema. The current solver supports degrees 3, 5, 7, and 9. Use these values.
- [ ] Derive the continuity bounds and derivative-handle row sizes from the requested degree. Cover omitted and invalid degrees, creation at each supported degree, continuity bounds, and valid and invalid handle rows in the existing engine tests.
- [ ] Update command help, the schema descriptions, and the walkthrough once the new creation contract is available.

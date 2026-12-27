# C2 continuity finding in the polynomial fit-point spline fitter

## Finding and status

CodeRabbit review thread [4908162953](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162953) concerns the new polynomial fit-point spline fitter in `solidcore/crates/solidcore-kernel/src/curve/fit_point_spline.rs`. The fitter was added on this branch by `deeddbed95` (`feat(kernel): add polynomial fit-point spline solver`); the file was absent from the checked-out `main` and `upstream/main` when compared during this conversation.

The review asks the implementation to assemble the solve in a local coordinate frame, check continuity on the reconstructed Bezier spans using their stored parameter intervals and an enclosed rounding-aware bound, and refuse with a typed error if the requested continuity cannot be represented. The item was previously set aside for human judgment. A shared and per-span local-frame change and a focused Rust regression have since been added. The exact CodeRabbit example has not yet been reproduced, and the returned spans still have no rounding-aware continuity postcondition.

## User action and possible code path

Joining two splines is not required. A possible workflow is:

1. Create or edit a polynomial fit-point spline, choosing points and derivative handles.
2. Request C2 continuity, then give one span a much shorter parameter interval than its neighbor. This can be done through `sketch.spline.parameter_interval` or the UI span-interval drag. The exact reproduction's zero endpoint tangents are a particular setup; ordinary UI gestures have not been shown to produce that exact case.
3. The sketch model refreshes the spline derivative cache and/or builds exact spans. `Sketch::exact_segs` passes the fit points, handle tips, degree, continuity, and parameters to the fitter.
4. The fitter solves any hidden interior derivatives, then `hermite_controls` turns the derivatives and each interval into absolute Bezier control coordinates. The spans are returned without a post-construction continuity check.
5. If rounding the absolute controls changed them enough, differentiating the stored controls with respect to the stored parameter could show a C2 gap at the joint, even though the construction used shared derivative values.

Relevant code: [`set_fit_point_span_parameter_interval`](../crates/sketch/src/model.rs:2660), [`Sketch::exact_segs`](../crates/sketch/src/model.rs:3206), the fitter signature and control construction in [`fit_point_spline.rs`](../solidcore/crates/solidcore-kernel/src/curve/fit_point_spline.rs:967), and [`hermite_controls`](../solidcore/crates/solidcore-kernel/src/curve/fit_point_spline.rs:748).

## Reproduction evidence and limits

The CodeRabbit comment gives one scalar arithmetic example: fit points at `1e8`, `1e8 + 1`, and `1e8 + 2`; zero endpoint tangents; and parameter intervals `1e-4` and `1`. A Python reproduction of cubic formulas reported a second-derivative joint gap of about `4.07`, compared with about `1.1e-7` after translating the same inputs to the origin.

That was a Python arithmetic reproduction, not a run of the Rust fitter or SolidCraft. Large absolute coordinates and highly uneven parameter intervals both occur in the example. The conversation found no isolation test establishing that either condition alone is sufficient or necessary; the short interval plausibly amplifies control-point rounding through interval powers when derivatives are recovered. A focused Rust regression through the actual fitter is still needed before treating the reported gap as confirmed product behavior.

## Fitter inputs and outputs

`fit_point_spline_beziers_with_parameters(points, handle_tips, degree, continuity, parameters)` accepts:

- Ordered 2D fit-point coordinates.
- Derivative-handle tips, arranged by fit point and derivative order. Some interior derivatives can be solver-owned, depending on degree and requested continuity.
- Degree 3, 5, 7, or 9, and a supported continuity order.
- Either no parameter array (unit intervals) or one strictly increasing parameter per fit point. Adjacent differences are the span intervals.

It returns a `Result` containing the Bezier control points for each span and the resolved derivative-handle tips. In the handles, order-`k` derivative offsets are scaled by `3^k`; the final fit point reverses odd-order handle direction. The reported concern is about the returned Bezier controls after conversion back to absolute coordinates.

## Normalization discussion

A homothety for a single span is mathematically valid if points and handle tips are transformed consistently, derivatives are scaled by the inverse scale, parameter intervals are preserved, and the controls are mapped back with the inverse transform.

The actual spline is a coupled chain: interior derivative values may be solved from equations involving both neighboring spans. Solving each pair independently would not ensure shared C2 derivatives. A common transform for the whole fit-point chain preserves one global solve. Per-span local frames may be usable for control construction after the global derivatives are known, with each derivative converted into that frame.

Either approach still maps control points back to large absolute coordinates. That final rounding can remain, so the reconstructed stored controls need a continuity check. Normalization can reduce intermediate cancellation; it cannot by itself establish that the returned representation retains C2.

## Existing continuity behavior

The fitter constructs adjacent spans from one shared derivative row, which enforces continuity in the construction equations. It does not then reconstruct derivatives from the returned control polygons and validate C1/C2 in the stored parameterization.

There is a separate [`spans_share_fit_point_handles`](../solidcore/crates/solidcore-kernel/src/curve/fit_point_spline.rs:388) helper. It extracts endpoint derivatives from adjacent Bezier control polygons and compares them with a floating-point tolerance. It does not itself check that the span endpoints meet. Sketch code uses it when grouping adjacent spans that can share fit-point handles ([`spline_points.rs`](../crates/sketch/src/spline_points.rs:170), called from span grouping at line 252). For cubic spans it compares first derivatives; for higher degrees it compares additional derivative orders. It compares local unit-span derivatives, takes no custom parameter intervals, and uses a tolerance rather than an enclosed error bound. It is therefore not a post-construction C1/C2 validator for this fitter.

## Open decisions before addressing the review

- Reproduce or disprove the reported gap through the Rust fitter, using the stated coordinates, endpoint handles, degree, continuity, and intervals.
- Decide the numerically stable solve/reconstruction approach and derive a rounding-aware bound for the returned controls in their stored parameter intervals. Do not substitute sampling or an un-derived tolerance for an enclosure.
- Reconcile the review's proposed typed refusal with the kernel rule in [solidcraft-kernel-rules](../.agents/skills/solidcraft-kernel-rules/SKILL.md): valid input must not become a refusal. Maintainer judgment is needed if the design would refuse an otherwise valid spline whose requested continuity is not representable in the stored controls.
- Add post-reconstruction continuity validation that measures the returned spans using their actual parameter intervals; decide what behavior is correct when the bound cannot certify the requested continuity.

## Continued discussion (2026-12-19)

- The fitter interpolates the supplied fit points with one polynomial Bezier span per adjacent point pair. It converts derivative-handle tips to derivatives, solves for solver-owned interior derivatives when needed, and constructs the spans. It is not a least-squares fit to sampled data. The current implementation does not check continuity on the returned controls after constructing them.
- The only reported numerical example is a C2 gap. C2 sensitivity to control rounding grows as `1/h^2`; C1 grows as `1/h`. This explains why the review focused on C2 but does not establish that C1 is safe. Any C2 postcondition should check C1 and C2 on the returned controls using the actual stored intervals.
- `spans_share_fit_point_handles` compares endpoint derivatives over local unit span parameters with a floating-point tolerance. It is used when grouping adjacent spans that may share handles. It is not called as a fitter postcondition and does not receive the custom intervals needed to validate global-parameter continuity.
- Repository guidance does not literally say that every runtime check needs a recovery path. The inference is from its two rules: valid input must not become a refusal, and the kernel must not return a wrong result as success. CodeRabbit's typed-refusal proposal is the review's suggestion; it may conflict with those rules for valid spline input.
- A common local frame across the spline chain is the chosen numerical direction because it reduces cancellation during solving and control construction. It does not, by itself, remove rounding when controls are converted back to the fitter's absolute-coordinate `f64` output. If a returned-control check can fail on valid input, the implementation needs a correction or a representation that preserves the local frame downstream; it must not silently return a spline outside the justified continuity bound or refuse valid input.
- The Python reproduction has not been confirmed by a regression through the Rust fitter. The current design still needs a justified rounding-aware bound and a no-refusal way to return a spline satisfying the accepted C1/C2 tolerance.

## Frame implementation and compliance assessment (2026-12-19)

- The continuity solve now subtracts one shared origin, chosen at the centre of the fit-point bounds, before combining endpoint coordinates. It derives handle offsets from the stored point/tip pairs, solves for shared interior derivatives in that chain frame, and only then restores absolute coordinates for the returned handle tips.
- Each two-point Hermite span is now constructed in its own midpoint-centred frame and scaled by the largest chord or parameter-scaled endpoint derivative displacement. The normalized Bezier controls and endpoint derivatives are computed in that frame, then controls are mapped back to absolute `f64` coordinates with the original fit points restored exactly at the span ends.
- A focused regression uses unit chords, zero endpoint tangents, and intervals `1e-4` and `1`. It checks the solved C2 tangent against the cubic closed form and compares both the resolved tangent and returned controls after translation by `(1e8, -2e8)`, allowing only the rounding associated with storing those absolute coordinates. The targeted test passed.
- These frames reduce cancellation during the shared solve and each span construction. They do not prove continuity of the returned absolute-coordinate controls: each span's interior controls are rounded when mapped back, and the fitter does not reconstruct C1/C2 from those controls using the stored intervals. Therefore we cannot document that this fitter meets a certified C2 requirement, or that it has the same structural guarantee as a control-point B-spline. A common derivative before conversion is not itself a guarantee after independently rounded span controls are returned.
- The control-point representation can encode continuity structurally through its knot multiplicities and shared control net. The fit-point API instead returns independent Bezier control polygons, and downstream sketch geometry consumes those polygons. We have not quantified extraction/evaluation rounding for control-point splines, so we should not claim that the two representations have identical numerical behavior.

### Route to compliance

The repository's kernel guidance requires valid input not to become a refusal, while the geometry guidance requires returned geometry to be correct to a justified rounding bound. A typed error for a valid spline whose requested continuity is not representable would conflict with the first requirement. The local-frame change alone does not reconcile the requirements. A complete design needs one of these approaches:

1. Keep a structurally continuous representation authoritative downstream. For example, solve and return a B-spline control net whose knot multiplicities encode the requested continuity, and preserve that representation for exact model operations instead of immediately replacing it with independently rounded spans. Bezier extraction may remain a derived representation, but its own rounding must be bounded where consumed.
2. If the API must continue returning independent Bezier spans, define the accepted continuity error in the stored parameterization, enclose the derivative mismatch including every control-point rounding, and correct the controls in their shared/local frames until the enclosure meets that bound. If the bound cannot be met for a valid input, route to another representation rather than silently returning an uncertified result or refusing the input.

Before closing the review, reproduce or disprove the exact reported example in Rust, decide which representation owns the curve for model decisions, and get maintainer agreement on the continuity bound and fallback representation. Do not mark the issue addressed solely because the framed regression passes; it validates translation stability for its case, not a general C2 certificate.

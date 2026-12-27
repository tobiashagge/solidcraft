# Fit-point spline representation work

## Agreed model

The fit-point data and requested differentiability define the mathematical spline. The fitter solves solver-owned derivatives so adjacent spans meet the requested order in exact arithmetic. Bezier spans are a computed representation; they need to meet the numerical needs of each consumer, but they do not need to encode Ck structurally.

The same distinction applies to control-point splines. Their control points and knots define the mathematical B-spline, and knot multiplicities determine its continuity. The code does not provide a general checked error bound for its extracted Bezier pieces. We should assess each representation at its consumers rather than assume that control-point extraction provides a numerical guarantee.

The current central conversion, `Sketch::exact_segs`, returns `Seg2` pieces without the source representation, fit parameters, or an error bound. Consumers include sketch solving, profile and editing operations, offsets, and drawing. The viewport also uses osculating circles as a UI control to display and manipulate curvature. Their source of truth should be the component of the acceleration handle perpendicular to the tangent, rather than curvature reconstructed from rounded Bézier controls.

## Current state (2026-12-20)

- Items 1–4 are committed separately as `95b9607b80`, `63683e9d6e`, `e6c749b1b6`, and `0156f177ee`. Their focused tests passed where code changed; item 4 was documentation-only.
- Item 5's proposed certificate derivation is committed as `2ba3881cd8`. It encloses the exact continuity solve, propagates that enclosure through Hermite controls and frame transforms, and bounds positional and derivative errors with Bernstein coefficient differences.
- The proposed solve needs a verified block-tridiagonal enclosure method. The existing outward-rounded interval arithmetic and small-system Krawczyk tools do not provide that solver, so item 6 needs a maintainer design review before implementation under `solidcore/AGENTS.md`.
- Item 7 still needs an agreed candidate space and precise optimization objective. Item 8 remains separate and needs human usability testing.
- CI and pre-push checks have not been run, as requested.
- `Nurbs::from_fit_points` and kernel `fit_splines` are a limited cubic natural/cyclic conversion precedent. They do not cover arbitrary fit-point handles, parameters, degrees, or requested Ck orders.

## Work sequence and commit structure

### 1. Derive endpoint tangents and curvature from derivative handles

**Commit:** `fix(sketch): derive spline endpoint directions from derivative handles`

For fit-point splines, compute `tangent_at` and `curvature_at` at their endpoints from the spline's first- and second-derivative handles. For degree 3 curves, which do not have accelleration handles, compute the acceleration exactly. Do not estimate these endpoint quantities by finite differences on the computed curve. Keep the control-point spline path based on its control-point definition, since it has no derivative handles.

### 2. Compute osculating circles from the acceleration handle

**Commit:** `fix(sketch): derive osculating circles from acceleration handles`

For each supported fit-point spline, compute the displayed osculating circle from the fit point, its tangent, and the acceleration handle's component perpendicular to that tangent. For degree 3 curves, which do not have acceleration handles, compute the second derivative exactly, not using finite differences. The circle display and its drag interaction must use the same handle-defined curvature. Changing only the tangential acceleration component must not change the circle; changing the normal component must change it according to the curvature it defines. Do not reconstruct the source curvature from the rounded Bézier controls.

### 3. Verify the local-frame fix and exact report

**Commit:** `fix(kernel): construct fit-point spans in local frames`

Keep the existing shared-chain and per-span frames. Extend the regression to use the exact CodeRabbit inputs: points at `1e8`, `1e8 + 1`, and `1e8 + 2`, zero endpoint tangents, cubic C2, and intervals `1e-4` and `1`. Reconstruct endpoint derivatives from the returned controls using the actual intervals, and compare against the same case translated to the origin.

If the exact case exposes a defect in the local-frame change, amend this commit. The acceptance criterion is a derived numerical comparison against the source continuity equations and f64 storage rounding, not a test bound chosen to fit the output.

### 4. Finish the consumer audit and document its contract

**Commit:** `docs(sketch): define spline representation and consumer contract`

Trace each in-repository consumer of fit-point and control-point spline data. Classify whether it needs positional geometry, endpoint tangents, curvature, or a declared Ck order, and whether it uses the source definition or extracted `Seg2` pieces. State the parameterization and accuracy each consumer relies on.

The current `plan/` directory is gitignored. This plan is local; the eventual consumer contract needs a tracked documentation location or API documentation suitable for the affected code.

### 5. Research and specify representation-error bounds

**Design step before implementation.** Research a sound way to bound, for a particular spline, the difference between its source definition and a computed representation. Include the continuity solve, local-to-absolute coordinate mapping, Bezier coefficient rounding, and endpoint derivative discrepancies at the actual span intervals.

Specify the quantities consumers can request, such as per-span positional deviation and per-joint derivative mismatch by order. Define how the bound function reports cases where it cannot certify a finite useful bound. Review the existing cubic compact-fit reconstruction check as a limited precedent; do not treat it as a general certificate.

If there is no clear, derived path to a guaranteed bound, keep this as research and design work rather than implementing an estimated tolerance. Record the derivation and applicable literature in a tracked design note before coding the bound function.

### 6. Implement a guaranteed bound function

**Commit:** `feat(kernel): bound spline representation error`

Implement the bound method from the accepted derivation in `solidcore/`. It should report bounds relevant to the consumer's requested representation and continuity order, including the effects of floating-point solving and control construction. Test exact or closed-form cases, translated cases, uneven intervals, and ill-conditioned or uncertifiable cases.

### 7. Produce a Bezier spline within a requested bound

**Commit:** `feat(kernel): produce bounded Ck Bezier representations`

Use the bound function to produce a Bezier representation with the requested differentiability and error limit, minimizing the agreed error measure. First define what “as little error as possible” means for this conversion (for example, maximum positional deviation while satisfying the requested continuity and derivative bounds).

Return a candidate only when its requested continuity and error bound are certified. Otherwise return a typed conversion failure. This failure concerns the requested representation and must leave the valid source spline intact; it must not silently lower the source spline's declared differentiability.

### 8. Add the nearest-representable handle-drag behavior

**Commit:** `feat(sketch): project handle drags to representable curves`

Keep this UI work separate from the numerical core. Use the bounded conversion path to map the mouse's desired handle configuration to a representable curve and display the resulting resolved handles. Define what “nearest” measures before implementation, and ensure rounding is included in the certification.

Require human usability testing before treating the commit as complete. Test ordinary drags, extreme drags, short and uneven intervals, supported degrees, undo/redo, and how clearly users understand a handle that does not exactly follow the pointer. Keep findings and fixes in this UI commit.

## Verification boundaries

- Run focused tests for the affected kernel or sketch crates with each code commit.
- Use the exact reported case and consumer-specific checks to validate the representation contract.
- Defer full CI and pre-push checks until the implementation work is complete and those checks are authorized.
- Do not mark the CodeRabbit issue resolved solely because local-frame construction passes; the derived-representation and consumer guarantees must also be established.

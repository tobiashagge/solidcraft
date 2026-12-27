# PR #27771 — prioritized review and validation plan

Snapshot: 2026-12-14 (local). Source: [PR #27771](https://github.com/tangency-labs/solidcraft/pull/27771), its comments/review threads, current checks, and the local CI recovery records.

## Current state and work to preserve

- PR is still a draft at head d3c2c3e18cc9a133b0fe4cb3f376650347f3bf1b.
- GitHub's PR API still reports base SHA d21e3876 and dirty/conflicting status. Current upstream main is 4bdf55c4. A read-only merge-tree comparison of current upstream main against the pushed PR head reports conflicts in:
  - crates/engine/src/apps.rs
  - crates/engine/src/plugin/tests.rs
  - crates/ui-egui/src/save_job.rs
  - tools/synthetic-step/generate.py
  - xtask/app-geometry.txt
- The Dec 9 maintainer comment listed four conflicts. The five paths above were rechecked against current upstream main after the push; recheck GitHub's mergeability after it refreshes to that base.
- Existing local work includes edits in crates/testkit/src/lib.rs, crates/ui-egui/src/scenario.rs, and xtask/src/drawing_corpus/tests.rs. Preserve all of it. The navigation fix is in pushed commit d3c2c3e18c. The status notes and GitHub snapshot under PR-27771-* are evidence, not source files to stage. This plan is also intentionally outside the PR diff.
- The focused UI test for the navigation fix completed: cargo test --locked -p solidcraft-ui-egui --lib prefs::spline_gesture_modifier_tests — 3 passed, 0 failed, 0 ignored. It took 135m 21s to build the test profile. Do not start it again unless its inputs change.
- The prior full workspace test run is recorded in PR-27771-ci-run-status.md and target/ci-runs/pr27771-ci-20261212-latest-main-5739f16448/attempt-12-parallel-workspace-tests-retry/. It ran on 44cb31a against an older base, emitted 120 summaries and exited nonzero. Reuse matching passing results and the recorded focused reruns; do not repeat the workspace run.

## GitHub instructions and requested work order

### Session 1 — Project owner’s blockers

Work through the maintainer’s Dec 14 comment first: [owner’s review](https://github.com/tangency-labs/solidcraft/pull/27771#issuecomment-7711377750).

1. Fix the PR’s failing new SolidCore test:
   - Test: cad-geom::clipped_dashes::tests::a_huge_projected_guide_is_clipped_before_generating_a_bounded_number_of_dashes.
   - The owner reports a panic at solidcore/crates/cad-geom/src/clipped_dashes.rs:147 after asserting four dashes for a guide from -1e7 to 1e7 clipped to [0, 100]².
   - Derive the expected dashes or repair append_clipped_polyline_dashes; do not adjust the expectation to match an unexplained run.
2. Resolve the SolidCore fmt/clippy panic-site failures in fit_point_spline.rs:
   - Vec::with_capacity in bezier_derivatives_at, bezier_endpoint_derivatives, and default_fit_point_spline_handle_tips.
   - copy_from_slice in bezier_is_forward_on_chord::check.
   - f64::clamp in cursor_refinement_step.
   - Return typed errors where needed, or prove the call safe with a reason in scripts/ci/panic-sites.tsv using the repository checker.
3. Correct the PR description checks:
   - Put the Changes a default line in the form the repository checker accepts, and state exactly which existing spline drags change before/after.
   - Add a Test change explanation deriving each changed existing test expectation, or revert that expectation edit.
   - The owner says changing an intentional existing UX default needs owner approval before landing. Keep the draft’s stated behavior accurate and obtain that approval before landing if an intentional default change remains.
4. Remove the unrelated test-only super::quiet_child() line from apps/solidcraft/src/native_crash.rs, or document why this spline change requires it.
5. Re-run the stale clippy check after the actual main conflicts are resolved. The owner specifically says the current clippy result is stale against main.

The owner’s semantic review of the spline math, old saved sketches through the two format-pending files, and drag paths is expected after CI is green. It has not happened yet.

### Session 2 — Other GitHub checks, mergeability, and saved validation

- Before the latest push, head 89613baf had failed ci, SolidCore checks (tests), SolidCore tests (6/6), SolidCore checks (fmt and clippy), and PR checks. The owner's items above explain these failures; the ci and SolidCore checks are aggregators of the underlying test/clippy failures, not extra independent failures. PR checks is the description issue in Session 1.
- After pushing d3c2c3e18c, GitHub reports no checks on branch claim-27765 and the PR remains dirty/conflicting. The CodeRabbit thread for 4908162951 is resolved with a reply naming the pushed commit. Other CodeRabbit threads remain open.
- The owner’s earlier Dec 9 comment asked to merge main because GitHub then reported four conflicts and no CI ran until resolved: [main/conflict comment](https://github.com/tangency-labs/solidcraft/pull/27771#issuecomment-7538851818). It also says to keep main’s xtask/app-geometry.txt list and remove only lines made stale by this change. The user’s later procedure governs how to handle it: update main, inspect mergeability, preserve the tested branch if there are no conflicts, and merge/resolve only when a real conflict is reported. There are now five actual conflict paths listed above.
- Resolve the conflicts against the refreshed upstream main without discarding local work. Afterward, compare the resolved diff and test/dependency fingerprints with the saved CI evidence. Run only checks and tests made stale by changed conflict paths or fixes, and only in affected crates. If main moves again, repeat the mergeability check; resolve another conflict only if it exists, and rerun only results made stale by that resolution. Do not restart the full workspace CI just because main moved.
- The maintainer’s validation note says cargo xtask lists and cargo xtask layers passed on the current branch; the focused CLI inventory test passed on the preceding integration point. Reuse these results unless their inputs change.
- The prior full-run record includes historical failures and diagnoses. Focused drawing, IGES, and plugin reruns were recorded as passing on an earlier tree. The Windows STEP export digest mismatch is a known platform-specific result from that old run; do not update a golden from Windows output or treat it as a new current failure. Confirm only whether a relevant current check needs rerunning.
- Once the owner blockers and remaining review fixes are complete, check GitHub’s latest status rather than rerunning an unchanged failed job without evidence that its inputs or runner changed.

### Session 3 — Remaining current CodeRabbit findings

The owner identified ten Major CodeRabbit threads that were current at 89613baf; nine older threads are outdated. Thread 4908162951 is now fixed, commented on, and resolved. Verify each remaining thread against current code, fix or briefly answer it in its own thread, and keep CodeRabbit fixes in separate commits as requested. Links below point to the individual findings.

1. [4908162917 — sketch_drag.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162917): preserve the explicit fixed-point hold during cursor correction.
2. [4908162921 — curves.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162921): do not synthesize handles when evaluating a legacy cubic with no stored handles.
3. [4908162924 — link_identity_tests.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162924): create reference derivative rows after lone points, matching production row ordering.
4. [4908162930 — model.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162930): exclude generated spline derivative points from whole-sketch hole placement.
5. [4908162936 — model.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162936): reject constraints on guides with solver-owned tangent endpoints.
6. [4908162940 — spline_points.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162940): prevent joining splines beyond the document reader’s point-count limit.
7. [4908162946 — spline_points.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162946): refuse control-spline conversion while the spline belongs to a pattern unless copies and constraints are migrated.
8. [4908162948 — sketch_tools.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162948): preserve the pending spline when right-click cannot commit an over-limit draft.
9. [4908162951 — viewport.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162951): use a non-conflicting spline chord; preserve Alias Shift+Alt+left orbit and Maya Alt+left orbit. Fixed in pushed commit d3c2c3e18c, with the focused UI test passing (3 tests). The thread was commented on and resolved: https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4924814235.
10. [4908162953 — fit_point_spline.rs](https://github.com/tangency-labs/solidcraft/pull/27771#discussion_r4908162953): assemble in a local frame and check C2 continuity on the returned, stored-parameter spans with an enclosed rounding-aware bound; return a typed refusal if the requested continuity is not representable.

Group validation by affected crate and changed inputs, but keep each CodeRabbit issue in its own commit. Do not repeat a test whose source, dependency closure, and executable fingerprint still match a recorded pass.

## Completion loop and current limits

1. Preserve all current source edits and CI evidence.
2. Complete Session 1, then refresh and resolve the five real main conflicts as required by Session 2.
3. Run only affected-crate checks/tests that changed inputs made stale; keep matching prior full-run results.
4. Complete the remaining current CodeRabbit threads in separate commits and validate their affected crates only.
5. Recheck the latest main/PR mergeability. If another conflict exists, resolve it and rerun only checks made stale by that resolution. If none exists, do not merge main into the feature branch just to catch up.
6. The standalone CodeRabbit fix was pushed at the user's direction. The PR remains draft; no ready-for-review change was made. Resolve the current five main conflicts and recheck resulting CI before any later readiness decision.

## Relevant repository guidance

- Root AGENTS.md: no UX default change without owner approval; no panic/unwrap/expect/unsafe in production; validate hostile numeric inputs and cap sizes; all geometry math belongs in solidcore; use exact geometry for decisions; tests go in existing area files; do not edit generated files. Before pushing, the repo calls for cargo xtask ci.
- CONTRIBUTING.md and .agents/skills/solidcraft-contributing/SKILL.md: keep one topic; inspect overlapping PRs; disclose validation honestly; do not publish without approval; heavy native/GPU/reference checks require a maintainer’s approved-for-ci label. Owner approval for an intentional UX default change is distinct from asking maintainers to review a draft.
- .agents/skills/solidcraft-shared-controls/SKILL.md and .agents/skills/solidcraft-ui/SKILL.md: keep gestures shared and routed through the existing navigation path; preserve established selection/navigation chords; use existing theme and container rules.
- .agents/skills/solidcraft-tests/SKILL.md and .agents/skills/solidcraft-kernel-rules/SKILL.md: put regression tests in existing test modules; test only affected packages for this work; derive changed expected values; never loosen bounds or ignore tests to make CI pass.
- solidcore/AGENTS.md: before kernel edits, read the applicable solidcore reference docs and code history; prove numerical results directly; no unsafe or panic-prone operations, unchecked allocations, or unbounded recursion; use typed SolidError results and a regression test. The C2 finding needs a rounding-aware enclosure, not sampling or an estimated tolerance.
- .agents/skills/solidcraft-crash-safety/SKILL.md: hostile inputs and production panic paths must return errors; crash fixes need a regression in the existing area test file.
- .agents/skills/solidcraft-file-pr/SKILL.md: PR diffs must not contain plan/, target/, generated, or media files; describe behavior and validation in the PR body. Keep this plan and the existing run snapshots out of the PR.
- .agents/skills/solidcraft-babysit-pr/SKILL.md and plan/long-ci-recovery.md: preserve completed results by source/dependency fingerprints; rerun only incomplete or stale work. Before any later push, run the repo-required check appropriate to changed files, avoid re-running the full CI already recorded, and monitor parallel work. Pause schedulers and stop lower-priority workers only when multiple jobs are paging under pressure; allow one isolated task to use swap. After a push, use the provided PR watcher rather than a fast polling loop.

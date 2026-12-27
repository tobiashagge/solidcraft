# Test changes for PR #27771

## Scope

This inventory compares the proposed PR merge with `upstream/main` at `044172578ecce6f38d942dd686d448596fbbd230`. The merge is still uncommitted. No tests or CI checks have been run, as requested.

The resolutions below are draft explanations for review. They are intended to help supply the `Test change:` explanation requested in the PR review; they are not a claim that every change is already approved.

## Existing tests whose fixtures or expectations changed

### Spline handle storage and legacy repair

- `crates/doc/src/format.rs`: the tangent repair fixture and sampling helper now represent `handles` as one row per fit point. `repair_multiple_splines_and_surviving_guides` now includes two splines. `loading_discards_unrepairable_spline_handles` now expects one derivative row per fit point after invalid guide lines are removed, rather than expecting the handle list to be empty.

  **Resolution:** `CurveKind::Spline::handles` now stores derivative handles in per-fit-point rows. Removing malformed construction guide lines does not erase the spline's derivative points. The updated assertions cover the new representation and preserve the existing geometric and validation checks.

- `crates/doc/src/drawing_tests.rs::sheet_sketch_load_restores_a_missing_spline_tangent_line`, `crates/doc/src/named_projection_tests.rs::projecting_a_fit_spline_keeps_edited_tangent_handles_on_parallel_and_tilted_planes`, and `crates/engine/src/drawing_scene_tests.rs::sheet_spline_handles_are_retained_and_bounded`: fixtures use nested handle rows; readers select the first derivative handle in a row. The drawing-scene test still checks that oversized row data is bounded.

  **Resolution:** These are fixture/access updates for the new per-fit-point row shape. The tests continue to cover guide restoration, projection, retained handles, and size limits.

- `crates/engine/tests/unit/cmd/sketch_clipboard_tests.rs`: guide ownership and point remapping now traverse handle rows. `crates/engine/src/cmd/sketch_modify_tests.rs::a_reversed_spline_runs_the_other_way_along_the_same_path` flattens handle rows when checking point identity; the copy-through fixture also includes fit differentiability and parameter values.

  **Resolution:** Clipboard remapping and spline reversal must account for every derivative point in the row representation. The path/reversal assertions are unchanged in purpose. The copy-through fixture now carries the additional spline metadata that the current representation stores.

- `crates/engine/src/view_display_tests.rs::spline_tangent_guides_are_hidden_from_normal_sketch_drawing_and_extend_both_sides`, `crates/sketch/src/tests.rs::spline_handle_preview_matches_the_stored_handles`, and `crates/ui-egui/src/sketch_drag_ui_tests.rs::a_shown_tangent_handle_is_stored_and_turned_by_a_drag` read the first handle from a row. `crates/sketch/src/tests.rs::spline_variants_round_trip_after_deleting_guides_and_points` now expects non-control fit splines to retain rows, while control splines still have no derivative-handle rows.

  **Resolution:** The UI and preview checks now read the first derivative handle in each point's row. The round-trip assertion distinguishes control-point splines from fit-point splines under the new model; it does not weaken the control-spline check.

### Fit-point dragging and command state

- `crates/engine/src/cmd/sketch_drag_live_tests.rs`: `untouched_spline_handles_follow_a_dragged_fit_point` is now `fit_point_drag_preserves_each_spline_handle_vector`. It compares each handle's offset from its fit point before and after a drag. It also exercises a previously turned handle.

  **Resolution:** This is a behavior change, not just a fixture migration. `sketch_drag.rs` carries unlocked derivative-handle points with the dragged fit point, so the test now checks that their relative vectors are preserved. 

- `crates/engine/src/cmd/sketch_create.rs::reset_tangent_handles_gives_back_the_spline_through_its_fit_points`: wording now calls these “legacy tangent handles”; the assertions still check that reset removes the legacy guides and points, leaves the fit points unchanged, and can be undone.

  **Resolution:** The wording distinguishes the older tangent-handle reset command from the new derivative-row model. The undo and geometry assertions remain in place.

- `crates/engine/src/schema/sketch_session_tests.rs::schemas_and_the_key_check_agree` now includes the `fixed` field in the drag parameter schema. `crates/sketch/tests/cursor_target.rs::a_material_point_on_a_link_follows_without_relaxing_its_length` passes an empty fixed-point list to the expanded movement helper.

  **Resolution:** These are call/schema updates for the new optional fixed-point input, which in turn supports new drag semantics for the derivative-handle editing mode. The cursor-target test still requests the prior behavior by passing an empty list.

- Existing point-drag state assertions in `crates/ui-egui/src/sketch_drag_ui_tests.rs` now destructure a four-field `point_drag` tuple instead of a five-field tuple.

  **Resolution:** The drag state now groups the transform in `PointDragTransform`; these assertions still inspect the dragged entity and do not change the tested interaction. The change in tuple structure was introduced to allow tangent handle dragging to account for horizontal and vertical constraints.

### Test isolation and platform-specific expectations

- `crates/control/src/server.rs` changes a server test that expected `read_line` to return EOF to accept either EOF or `ConnectionReset`.

  **Resolution:** The assertion appears to allow the connection-reset result from a client half-close, likely on Windows. The diff alone does not establish which platform or observed failure required this change. **Author justification:**

- `crates/ui-egui/src/file_load.rs::a_staged_design_open_shows_an_import_only_while_its_file_is_read` gives its STEP fixture unique text before importing it.

  **Resolution:** The test comment says UI tests share the kernel's recent-import cache; unique fixture text prevents another test from prepopulating the import entry this test is meant to exercise.

- `crates/ui-egui/src/save_job.rs` recursively normalizes the temporary path throughout the saved JSON and compares revision numbers by whether they changed.

  **Resolution:** The helper removes path and revision-number variability from the comparison while retaining the original path check and the semantic “did this save change the design?” result.

- `apps/solidcraft-cli/tests/integration.rs`, `crates/engine/tests/integration.rs`, and `crates/ui-egui/tests/integration.rs` normalize CRLF to LF when reading the built test-file list. `scripts/test-format-pending.sh` converts Git-for-Windows paths with `cygpath` before invoking the shell script.

  **Resolution:** These changes normalize platform-specific path and line-ending forms in the test harness; they do not alter the product behavior being tested.

## Added regression coverage

These tests add coverage without replacing an existing assertion. Their presence alone does not resolve the separate pending CodeRabbit thread noted below.

### Spline commands, conversion, and construction

- `crates/engine/src/cmd/sketch_create.rs`: `degree_five_fit_clicks_preserve_cubic_shape_and_drag_sets_tangent`, `degree_five_derivative_handles_preserve_then_change_endpoint_curvature`, `degree_five_split_command_keeps_shared_fit_point_and_exact_shape`, `spline_conversion_commands_preserve_exact_shape`, `spline_degree_differentiability_and_parameter_commands_update_the_spline`, and `spline_join_command_keeps_adjacent_straight_spans`.
- `crates/sketch/src/spline_points.rs`: `solver_owned_tangent_guides_cannot_be_constrained_as_independent_lines`, `join_preserves_the_selected_joint_id_and_connected_geometry`, `join_refuses_selected_joint_that_would_detach_other_geometry`, `join_refuses_a_spline_that_exceeds_the_document_point_limit`, `split_remaps_point_along_with_the_solver_length_measure`, `split_copies_construction_and_fixed_flags_to_both_halves`, `increasing_polynomial_fit_spline_degree_keeps_fit_points_and_tangents_and_bounds_higher_handles`, and `removing_an_endpoint_reorients_the_new_final_tangent_and_refuses_a_fixed_tip`.
- `crates/sketch/src/tests.rs`: `quintic_split_keeps_exact_spans_and_separates_shared_tangent_handles`, `degree_five_control_spline_converts_to_one_unit_interval_fit_spline`, `degree_five_unit_handles_work_with_coincident_fit_endpoints`, `deleting_quintic_spline_removes_its_derivative_points`, and `coincident_spline_endpoints_count_as_a_shared_joint`.
- `crates/sketch/src/curves.rs::legacy_cubic_without_handles_uses_the_natural_fit_for_repeated_points`.

  **Resolution:** These additions exercise the newly supported fit-spline operations, representation changes, constraint handling, and shape-preservation paths. No old expected result was changed in this group.

### Dragging, constraints, and undo

- `crates/engine/src/cmd/sketch_drag_live_tests.rs`: `cursor_correction_keeps_explicitly_fixed_coincident_points_in_place`, `a_live_drag_keeps_one_undo_step_when_history_is_full`, `a_live_spline_interval_drag_keeps_one_undo_step_when_history_is_full`, and `a_fixed_natural_spline_tip_does_not_renew_during_drag`.
- `crates/engine/src/cmd/sketch_ux_tests.rs`: `dragging_a_fit_point_translates_its_tangent_handle_without_turning_it`, `dragging_a_fit_point_does_not_hold_a_constrained_tangent_handle`, and `polynomial_spline_vertex_drags_only_move_free_derivatives_at_that_vertex`.
- `crates/ui-egui/src/sketch_drag_ui_tests.rs::mirrored_spline_tangent_drag_directions_are_consistent`.

  **Resolution:** The new cases cover fixed points, live undo history, solver-owned and constrained derivative points, and mirrored UI drag directions. They complement the changed drag-vector test above.

### Projection, visibility, and source-derived values

- `crates/doc/src/format.rs::loading_keeps_a_constraint_on_a_replaced_spline_handle`.
- `crates/doc/src/project.rs::parameterized_cubic_projection_preserves_exact_spans`.
- `crates/engine/src/cmd/features.rs::whole_sketch_holes_skip_fit_spline_derivative_points`.
- `crates/engine/src/view_display_tests.rs::tangent_guides_stop_at_an_endpoint_shared_by_two_splines`.
- `crates/sketch/src/link_identity_tests.rs::linked_legacy_cubic_handles_follow_a_translated_source_without_rebuilding_ids`.
- `crates/sketch/src/solver.rs::endpoint_direction_and_curvature_follow_derivative_handles` and `crates/sketch/src/tests.rs::spline_osculating_circle_uses_normal_acceleration_handle_component`.

  **Resolution:** These add checks for repaired constraints, parameterized projection, selection/visibility, linked curve identity, and derivative-handle-based direction and curvature behavior.

### Released interval search

- `crates/ui-egui/src/viewport.rs::released_curve_drag_keeps_searching_from_its_final_pointer_during_new_input`.

  **Resolution:** The test verifies that a queued release-position search remains queued and eventually completes after a key event. The unresolved CodeRabbit thread says a later input that changes the document revision can still invalidate the queued search. This test does not establish that case, so that thread should not be marked resolved based on this test alone.

## Test manifests and support files

- `tests/kernel-cases/EXEMPT` adds the fit-point spline editing commands to the exemption list.

  **Resolution:** These are 2D sketch-edit commands, not kernel-case geometry operations; the entries point to the command-level tests above.

- `tests/units/length_fields.txt` lists the new `fit_point_5` point and length-expression fields.

  **Resolution:** This updates the unit-field inventory for the new command schema.

- `scripts/fold-format-pending.sh`, `solidcore/scripts/ci/panic-sites.tsv`, and `xtask/app-geometry.txt` also change in the proposed merge; they are build/CI metadata rather than existing test assertions.

  **Resolution:** No existing test expectation is changed by these entries.

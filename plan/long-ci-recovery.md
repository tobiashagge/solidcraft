# Long CI recovery plan

This file contains the repeatable recovery procedure. It must not be used as a log of one CI run. Put each run's status, binary summaries, and resource samples in a separate untracked status file.

## Record a run before starting it

Create a unique run folder under target/ci-runs, which is already excluded from Git. Keep these artifacts together:

- A manifest with run ID, repository root, branch, HEAD, base SHA, dirty and untracked source changes, Rust/Cargo versions, command, test filters, target directory, and relevant environment variables.
- The full stdout and stderr log.
- A live status file and an append-only event file.
- Resource samples and a final exit-code record.
- The active user goal/objective, required order of operations, and any explicit constraints on commits, pushes, or review work. Keep this in the run-specific status file, not in this reusable procedure.
- A complete working-tree inventory: tracked diffs, untracked non-ignored files, and known ignored run/build outputs. Save each path, content hash, size, modification time, classification, and intended owner/purpose. Never infer that an untracked file is irrelevant or disposable just because Git does not track it.

Record the exact process ID and process start time. A Codex or terminal session ID is only a way to reconnect; losing it does not mean the process stopped. Do not start a second run until process state and the durable log show what happened to the first.

Use stable check names, not step numbers, because path-gated checks change the numbering. The existing cargo xtask ci --status-file option writes the active or last step, its state, and elapsed seconds. It is useful live status, but it is not a history and it does not resume a run. Keep the output log and run manifest as well.

## Protect the append-only event log

Treat the run event log as append-only. Add correction or clarification rows that reference the earlier event; do not sort, normalize, or rewrite existing rows during an active run. Before any required compaction, make a separate verified backup, write to a new temporary file from an explicitly assigned collection of lines, verify the expected line count and first/last rows, and only then replace the target. Check the exact absolute target path before writing. Do not use implicit pipeline state such as an unbound `$_` as file content. After each write, verify the appended row and the file length or hash.

If an event log is accidentally truncated, stop editing it and preserve the damaged file. Recover from a backup if one exists; otherwise reconstruct only from the run manifest, status file, command logs, per-binary results, and resource samples. Label the recovered entries as reconstructed, identify which original detail could not be recovered, and keep the original evidence files intact. The event log is an index, not the only record of CI progress.

## Save useful progress inside step 18

Treat the build and each test binary as separate work units:

1. Record completion of the workspace test-binary build. Preserve the Cargo target directory. Cargo's build cache keeps completed compilation work, so a retry of the no-run build should reuse artifacts instead of rebuilding everything.
2. Save one durable result for each of the 116 or otherwise enumerated test binaries: binary ID, executable/build fingerprint, exact test filter and environment, start/end time, exit code, pass/fail/ignored counts, elapsed time, and the captured output or its log offset.
3. Record wasm and doc-test side jobs separately. Their results must not be hidden inside the single CI step status.
4. Mark a binary complete only when its result and exit status are present. If the binary is still running at interruption, mark only that binary incomplete. Do not rerun binaries with a passing result whose executable and inputs are unchanged.
5. A failing test name and output are diagnostics. They explain why that binary is not complete and help scope the repair. They do not invalidate other passing binaries and do not, by themselves, preserve or resume a whole test step.

The current xtask test runner already prints a summary for every completed binary. For a successful binary it keeps only the summary; for a failing binary it also prints the captured test output. Preserve those per-binary summaries in the run log and index them in the status file. This is sufficient to retain completed-binary work. Do not require per-test checkpoints to skip a successful binary. Per-test progress inside a binary is optional diagnostic detail; if a binary is interrupted, the reliable default is to rerun that one binary.

Bind a passing binary result to the executable and its relevant source/dependency inputs, not just the current branch name. Build the binary ID from Cargo metadata's package `name` plus the target kind/name; never infer the package name from a version-only Cargo package ID. Assert IDs and executable paths are unique before running. On resume, reuse a result only when its fingerprint, test selection, and environment match. Fingerprint the resolved dependency closure, including package IDs/versions, activated feature sets, and dependency edges, alongside each workspace package's source hash. A `Cargo.lock` edit should invalidate only binaries whose resolved closure changed; if dependency closure evidence is missing or cannot be compared, conservatively invalidate the uncertain binaries and state why. If a changed file affects one binary's crate or dependencies, invalidate that binary and dependent binaries only. Do not silently discard unrelated matching results.

## Inventory untracked and recovered files

After every session/window reload and before changing the tree, capture both `git status --short --untracked-files=all` and `git ls-files --others --exclude-standard`, plus the tracked diff. Also inspect the run's known ignored output directories (such as `target/ci-runs`) without sweeping or deleting them. Compare this inventory with the run manifest and prior checkpoint; newly appearing files may be interrupted source edits, tests, fixtures, scripts, or evidence.

Classify every changed or untracked path before resuming:

- Source, test, fixture, configuration, build script, or generated input consumed by CI: preserve it and include its content hash in the relevant check/binary fingerprint, even if it is not staged or tracked.
- Run status, logs, manifests, and resource samples: preserve as recovery evidence and link them from the run record.
- Build/cache output: preserve for reuse and record its target directory and provenance; do not treat it as proof that current source was compiled unless fingerprints match.
- Editor temp files or unknown files: do not delete, stash, or ignore them until their origin and whether CI consumes them are established. If uncertain, record the uncertainty and conservatively invalidate only the checks/binaries that may read them.

Use timestamps only to help establish whether a file existed before a build; content hashes and build/dependency fingerprints are the identity evidence. If a source or test file appeared or changed while its binary was compiling/running, mark that binary dirty unless logs/build metadata prove the compiled executable contains the recorded content. Stop only the affected running binary, or let it finish and then rerun that binary; do not restart unrelated checks. An untracked file must not cause a whole-CI restart by itself.

For a failing binary, keep the test failure output and counts. After a repair, rerun the failed binary, or a narrower test only when the wider binary result can be validly combined with the retained results. Do not call step 18 green until every required binary and side job has an accepted successful result for the same relevant source inputs.

When a source change is isolated to a test helper or a small set of test call sites, inspect the diff and search all call sites before deciding the rerun scope. Rerun every test that exercises the changed path. Retain results for tests that provably do not call or depend on that path, and record the original and replacement counts. A test-only change can leave unrelated cases in the same binary valid; do not invalidate the whole binary automatically.

Build the smallest affected package and test target first. A package-only Cargo command can resolve a different transitive feature union than a workspace command. Compare the root package features and the changed code's relevant dependency feature closure. If the root features match and the changed path is feature-neutral, targeted results can validate the changed cases while the prior result covers untouched cases; record any remaining feature-graph difference and why it cannot affect that path. If a differing feature can affect the changed path, keep the targeted result as supporting evidence and find a narrower exact-graph route. Do not invoke a workspace-wide no-run build just to obtain one package's executable unless the feature difference intersects the changed path and no narrower route can produce equivalent evidence; record the expected cost and rationale first. A workspace no-run build compiles unrelated targets even though it runs no tests.

## Distinguish host and platform failures

For a local failure, compare the local OS, toolchain and environment with the actual job in .github/workflows/ci.yml before changing source or accepting a result. A platform-specific local check does not substitute for the canonical runner's result. Never change a cross-platform golden to match one machine's output without the derivation required by the test and kernel rules.

On Windows, before diagnosing an ACL test that invokes icacls, compare USERNAME and USERDOMAIN with whoami. A sandbox may run under a different token than those environment variables name; then the test grants access to the wrong principal. Keep the sandbox failure as evidence, rerun only the affected filters or binary under the host identity when available, and record both outcomes. Do not weaken the ACL assertion or alter product code to accommodate a mismatched sandbox token.

## Fix failures as soon as their binary finishes

Do not wait for the whole test suite to finish before starting work on a completed binary's failure. Once its full output is available, record every failing test in that binary, classify known failures versus regressions, and begin diagnosis and the smallest appropriate repair while unrelated binaries continue, provided the memory and processor budget allows. Fix all understood failures in the same binary before scheduling its single targeted rerun. Continue collecting results from independent binaries; a targeted rerun must not restart the suite.

Before editing, identify the affected binary's source, dependency, test-data, and generated-input closure. Keep the edit's scope explicit in the run event log. A result may be recorded as passing only if its executable and every input in that closure match the recorded fingerprint for the source being validated. If a relevant source, dependency, fixture, generated input, build option, or test environment changes before the binary result is accepted, mark that binary dirty/incomplete even if its old executable exits successfully. A pre-fix executable's result is diagnostic evidence only; it is never proof that the fix works.

If a fix would change code or inputs used by a test binary that is currently running, stop that exact test process before applying the fix. Record its PID, command/filter, stop time, and `stopped/dirty` outcome; do not stop the xtask parent or unrelated binaries. Apply the fix, rebuild the affected test executable and its changed dependencies, then restart that binary (or a narrower filter only when the retained coverage remains provable). If the runner cannot safely stop the individual child, wait only for that child to finish, mark its result dirty, and immediately repair and schedule its targeted rebuild/rerun; do not accept the stale pass. Unrelated in-flight binaries remain valid when their inputs and fingerprints are unaffected.

Before starting a repair build or targeted rerun alongside the suite, take a fresh resource sample. Keep the existing memory reserve (`max(4 GiB, 15 percent of installed RAM)`) and require no sustained page-outs. Also check CPU utilization and active worker count: if allocated CPUs are saturated (for example, over 85 percent utilization for two consecutive samples, or all allocated workers are busy), continue low-cost diagnosis and source review but defer another build/test until a worker or CPU headroom is available. GPU tests remain serialized as required, and concurrent builds must not contend for the same Cargo target lock. Record why concurrent repair work was safe or why it was queued.

As each binary completes, use the same loop: save its result, fix its ungraded failures immediately when safe, invalidate only affected results, rebuild and rerun only those binaries, and keep the rest of the suite moving. If a repair changes a shared dependency, invalidate every binary that depends on it, not the whole workspace by default. If the dependency closure or input fingerprint cannot be established, state the uncertainty and do not certify affected results.

## Record memory, swap, and parallel work

Capture samples before the run, every 60 seconds during long work, at each stage transition, and at exit. Include:

- Available physical memory in MB.
- Pagefile percent used and Pages Output/sec. Pagefile allocation alone is not proof of active pressure; sustained page-outs are.
- Private bytes, working set, CPU time, process name and PID for the largest Cargo, compiler (`rustc` or `clippy-driver`), xtask, and test processes. Clippy can run its compiler as `clippy-driver`; include that process in memory sampling and hard-floor decisions instead of assuming the compiler is named `rustc`.
- Total CPU utilization (or the available per-process/core equivalent), allocated CPU count, and queued/running workers, so a parallel repair build does not saturate the machine.
- Cargo build jobs, concurrent test binaries, threads per binary, GPU-specific serialization, and any other worker limits.
- Timestamp and current check, build crate, or test binary.

Use two memory limits. The preferred reserve for starting another build or test is max(4 GiB, 15 percent of installed RAM). If available memory is below it for two samples, start no additional resource-heavy work and reduce concurrency. For a single build already in progress, use a hard floor of max(4 GiB, 8 percent of installed RAM): it may continue below the preferred reserve only while remaining above this floor and Pages Output/sec stays at zero. If it falls below the hard floor for two samples, or Pages Output/sec is nonzero for three consecutive samples, stop the lowest-priority build/test and record its partial state. Calibrate the floor from observed page-outs and user-visible machine pressure; do not stop a single required job merely for crossing the preferred scheduling reserve. Increase concurrency only when measured peak memory per worker leaves the preferred reserve intact. Use past run samples to estimate peak memory; do not choose parallelism from CPU count alone. Record which setting produced the sample so a future run can use the estimate.

Use prior run status files to estimate peak memory and compiler-cache behavior. Treat those measurements as machine-specific estimates, not constants. If there is no recent sample for this machine, begin with low job counts and increase them only after measured headroom confirms the memory reserve.

Keep useful parallelism within both memory and processor budgets. Avoid starting multiple Cargo builds that contend for Cargo's target lock or multiply peak compiler memory. Light, read-only checks and source fixes may proceed alongside a long test when their inputs do not conflict. Start a repair build or targeted test as soon as a completed binary's issue is understood only when measured memory reserve, paging, and CPU headroom allow it; otherwise queue that verification for the earliest safe point while unrelated tests continue. Limit test-binary concurrency and per-binary threads using measured memory and CPU; serialize GPU tests where the runner requires it.

If a hard-floor stop interrupts Cargo while it is compiling test targets, distinguish cached completed dependencies from completed test executables and executed test results. Preserve the target directory and exact compiler log. Cargo can reuse completed artifacts, but it cannot resume a rustc process midway through a crate; the interrupted crate/test target may need to compile again. Until a test executable has completed with a recorded exit code, record no binary result. When available, use Cargo's JSON artifact stream to identify which test executables finished before the stop; if the log cannot identify the active target, record that uncertainty rather than guessing. Retry only the incomplete build/test work from the same target cache and exact CI profile, preserving all matching completed binary results. If a single compiler at one Cargo job repeatedly crosses the hard floor, reducing worker count further cannot address that per-process peak. Do not silently change the CI profile or compiler flags and call the result equivalent; first seek safe headroom by reducing unrelated machine load or use a machine with sufficient memory, and clearly report the smallest uncompleted unit if neither is available.

## Schedule checks by dependency, not by their displayed number

Before rearranging or recovering checks, inspect xtask/src/ci.rs, each check's implementation, and the matching GitHub workflow. Write a small dependency table for the actual checks, including required build artifacts, files read or written, Cargo-target use, GPU use, and estimated peak memory.

Schedule any ready, independent checks in parallel when the resource budget allows. Keep prerequisites explicit. In particular, the current CI implementation builds test binaries before running them, runs wasm and doc tests as side jobs alongside native tests, and runs some path-gated command checks after the test build because they need the built CLI. Do not assume that all 21 displayed positions are one dependency chain; also do not run dependent or resource-heavy jobs concurrently just to reduce wall time.

Use check names and dependency edges in the event record. A future scheduler may reorder independent checks, but it must preserve these prerequisites and produce the same required check results.

## Recovery procedure

After a window, extension, or Codex session reload:

1. Read the run's separate status file and manifest.
2. Restore the user goal from that status file and the current conversation. If recovery cleared or lost the active goal, recreate it with the same objective and constraints before continuing; do not replace a full task with a narrower CI-only goal. If the goal is still active, keep it and resume its recorded scope.
3. Capture and compare the full tracked/untracked/known-ignored inventory; classify and fingerprint new or changed files before deciding what is dirty.
4. Check the process ID and start time, live status file, output log, and event record. If the process is active, reconnect or tail that run. Never restart based only on a missing terminal/session ID.
5. If it completed, use its final exit code and per-check/per-binary records. If interrupted, retain all matching successful binary results and schedule only incomplete, failed, or invalidated work.
6. If a code or environment input changed, invalidate only the checks and binaries that depend on it. Keep the pinned base SHA fixed unless the task explicitly authorizes a new base.
7. Before claiming success, confirm every required check and test binary has a valid result and that failed known-failing tests were graded by the repository's configured rules.

## Manual resume when xtask has no resume command

The current `cargo xtask ci` command does not resume at a prior check or skip completed test binaries. Until a fingerprint-validating resume mode exists, do not invoke it again after an interruption or source fix as the default recovery action. Inspect `xtask/src/ci.rs`, the saved check log, and the binary inventory; reconstruct the remaining dependency graph and run only incomplete, failed, or invalidated checks/binaries with their original profile, filters, environment, base SHA, and resource limits. Preserve independent successful results whose inputs match. If the exact narrower invocation cannot be established, report the specific uncertainty and prove the smallest affected unit; never silently restart from check 1. A full run is justified only when the input/dependency change truly invalidates all required checks or when no sound smaller scope can be established, with that reason recorded first.

For a single Rust test binary, map its recorded binary ID to its Cargo package and target, then invoke only that executable with the exact CI arguments and environment. This repository's CI fallback first builds with `cargo test --workspace --profile ci --no-run`, then launches the resulting executables directly; capture the relevant executable path from Cargo's JSON `compiler-artifact` messages or the saved runner inventory. After a source fix, use that same workspace build context to refresh stale artifacts once, then run only the affected executable with its recorded filter and environment (`RUST_MIN_STACK`, thread/matrix limits, GPU serialization, and pinned base). Avoid `cargo test -p <package>` unless you prove its feature set matches the CI workspace build: without nextest, `cargo xtask fast -p` falls back to package-scoped Cargo tests and may resolve dependency features differently. `cargo xtask test -- <filter>` passes the filter to every test binary; it is not a per-binary resume and should not be used when only one binary needs rerunning. Direct executable runs do not apply xtask's known-failure grader automatically; preserve full output and grade failures against the same known-failing/quarantine rules as CI. For other CI checks, invoke the specific underlying command found in `xtask/src/ci.rs`, retaining Cargo's incremental artifacts and only the dependencies that check needs.

If `cargo test --workspace --profile ci --no-run` is interrupted before the complete binary inventory is emitted, first stop only the interrupted build process and preserve the JSON artifact stream and Cargo target directory. Parse the unique `profile.test=true` executable artifacts already emitted, exclude any binary the canonical CI runner excludes, and verify every executable exists. Compare the current source/dependency inputs against the run's pre-build inventory or recorded fingerprints; timestamps alone are insufficient. When they match, run those available binaries individually using the same test environment, fingerprint checks, and known-failure grader, and record each result. Keep the overall test step and build inventory explicitly incomplete: these partial results do not prove that remaining binaries, wasm, or doc tests passed. Resume the workspace no-run build from its existing target cache after partial binaries are collected; once the full inventory is available, reuse only matching results and run the new, failed, interrupted, or invalidated binaries. If a failure requires a fix, stop an in-flight binary only when the changed input is in its dependency closure, mark that result dirty, and rebuild/rerun that binary after the fix. Never label a partially built inventory or partial binary batch as a completed CI step.

If the tooling cannot recover a particular piece of progress, state the exact limitation, which completed work remains provable, and the smallest unit that must be repeated. Do not silently restart an entire multi-hour step.

## Implementation work needed for automatic recovery

The repository has a step-level live status file and textual per-binary summaries, but no CI resume command or machine-readable per-binary manifest. A follow-up xtask change should:

- Write the run manifest and append-only check and test-binary completion events while retaining the current human-readable log.
- Preserve the binary inventory and outcomes, including expected known-failing grading, and validate fingerprints before reusing a pass.
- Add a resume mode that skips only matching successful checks and binaries, then runs unfinished or invalidated units. Report the exact resume command and skipped work.
- Preserve resource samples and use measured limits to schedule independent ready checks without violating dependencies or memory reserve.
- Test pass, failure, interruption, fingerprint mismatch, expected known-failing results, and resuming with only the incomplete binary.

Until that exists, a future session can still retain work manually from the per-binary log, but it must validate the source/build identity and invoke only the remaining checks. It must explain any result that lacks enough evidence to trust; it must not restart the whole step silently.

# Resume local work on Arch Linux

This branch preserves the active local spline work and the `plan/` directory so development can
continue on the Arch Linux machine. It also contains the local merge of the latest `main` and the
compile fixes made while investigating the Linux build. No build or test suite completed here.

This is a migration branch, not the PR branch: `plan/` is included for transfer and should not be
included in a PR update.

## Install the tools

Update Arch and install Git, GitHub CLI, rustup, the C build tools, and pkg-config:

```sh
sudo pacman -Syu
sudo pacman -S --needed base-devel git github-cli rustup pkgconf openssl
```

The `github-cli` package provides `gh`; `rustup` provides the Rust toolchain manager. The project
pins Rust 1.99.1 in `rust-toolchain.toml` and requests `rustfmt`, `clippy`, and the WebAssembly
target. Install those components explicitly:

```sh
rustup toolchain install 1.99.1 \
  --component rustfmt \
  --component clippy \
  --target wasm32-unknown-unknown
```

Check the tools:

```sh
git --version
gh --version
rustup show
cargo --version
```

## Authenticate and clone the migration branch

Authenticate with GitHub using the browser flow. Do not put a token in this file or in a command:

```sh
gh auth login --hostname github.com --git-protocol https --web
gh auth status
```

Clone the repository without `--single-branch` so Git fetches the PR branch as well as the migration
branch. Then check out the migration snapshot and open it in VS Code:

```sh
mkdir -p ~/src
cd ~/src
git clone https://github.com/tobiashagge/solidcraft.git solidcraft
cd solidcraft
git switch migrate-to-linux
code .
git status --short --branch
```

The migration branch contains the current PR work and the transferred `plan/` files. The original
PR branch is also fetched as `origin/claim-27765`. It predates the local main merge captured by the
migration branch.

The migration branch includes `plan/`, so do not use its head as the PR head. Its parent commit
`644f312b1e` contains the current code state without the plan files. To start a clean code branch
from that state, use:

```sh
git switch -c continue-pr-27771 644f312b1e
```

The existing `plan/` ignore rule remains in place. The tracked plan files are present on
`migrate-to-linux`; new plan files remain ignored unless added explicitly.

## Build and resume PR work

First try the desktop build on Arch:

```sh
cargo build -p solidcraft
```

This branch has not completed a build or tests. Before pushing code to a PR branch, review
`plan/changed-tests.md`, resolve the outstanding test questions, and follow the repository's
pre-push guidance with `cargo xtask ci`.

Keep `migrate-to-linux` as the transfer branch while it contains `plan/`. Do not use it as the PR
head; make a clean PR branch without `plan/` when preparing the PR update.

## Package references

- GitHub CLI on Arch: <https://archlinux.org/packages/extra/x86_64/github-cli/>
- rustup on Arch: <https://archlinux.org/packages/extra/x86_64/rustup/>
- Rustup: <https://rustup.rs/>

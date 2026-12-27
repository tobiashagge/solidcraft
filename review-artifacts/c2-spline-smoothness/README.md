# Spline smoothness comparison

From the repository root, run:

```sh
python review-artifacts/c2-spline-smoothness/c2_spline_smoothness_comparison.py
```

The command regenerates `c2_spline_smoothness_comparison.html` in this directory with the default 100 accepted starts per continuity order (`d=4` through `8`) and up to 100 search candidates per start. It needs Python 3, the repository Rust toolchain, and the Rust dependencies available to Cargo; the worker runs in offline mode.

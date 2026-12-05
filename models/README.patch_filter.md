# Patch-change filter reference

`patch_filter.py` models the filter of docs/design.md section 5.2 and later
serves as the HLS reference. It needs NumPy.

- A patch is sent when its mean absolute difference from the last version sent
  is strictly above the threshold. It compares integer sums, so hardware can
  match it exactly.
- The first frame is sent whole. With `refresh_period` N, frames 0, N, 2N, ...
  are sent whole.
- `error` is the per-patch mean absolute difference between the host's copy and
  the true frame, assuming no packet loss.
- `message_bytes` follows the section 6.1 payload (2-byte index per patch).
  `frontend_estimates.py` assumes 4 bytes, so its section 8 figures are
  slightly larger (237,132 B against 236,518 B for 307 changed patches).

Tests: `tests/test_patch_filter.py`. `patch_study.py` sweeps it over DROID;
see [results/patch_change.md](results/patch_change.md).
`encoder_study.py` measures how far the filtered frames move the vision
encoder's features (NumPy, OpenCV, PyTorch, transformers); see
[results/encoder_sensitivity.md](results/encoder_sensitivity.md).

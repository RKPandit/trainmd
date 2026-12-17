# Vendored OpenML cache — Adult (OpenML `adult`, version 2, data id 1590)

CI and every data-prep run read Adult from HERE, never from the network (DECISIONS 2026-12-17).

- **What:** scikit-learn's own on-disk OpenML cache (`fetch_openml(data_home=...)`) for `adult` v2: the four
  API JSON responses and the ARFF data file (file id 1595261), exactly as written by the original canonical
  fetch on 2026-09-07 — the fetch the committed `reference/data_manifest.yaml` pins were derived from.
- **Pinned:** `SHA256SUMS` lists every file. `data_prep.py` verifies all of them BEFORE calling
  `fetch_openml`, and refuses to run if any is missing or differs; since scikit-learn downloads only a file that
  is absent from its cache, a verified cache means no network access. The prepared splits are then checked
  against `reference/data_manifest.yaml` as before.
- **Why vendored:** the OpenML API began returning non-JSON responses to CI (nightly red from 2026-10-20),
  and a benchmark's ground truth must not depend on a third-party service being up.
- **Source / licence:** Becker, B. & Kohavi, R. (1996), *Adult*, UCI Machine Learning Repository,
  https://doi.org/10.24432/C5XW20 — CC BY 4.0; distributed via OpenML (https://www.openml.org/d/1590).

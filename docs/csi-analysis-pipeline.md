# CSI Analysis Pipeline

The analysis pipeline reads labelled captures produced by
`tools/csi_logger.py` and generates validation results, summaries, preliminary
baselines, plots, and a Markdown report.

## Install

From the repository root:

```bash
python -m pip install -r analysis/requirements.txt
```

## Run

```bash
python analysis/csi_analysis.py --data-dir data/raw --output-dir results
```

The input directory must contain `metadata.csv` and the raw capture CSV files
named in that metadata.

## Outputs

- `report.md` — proposal-ready summary with tables, metrics, figures, and the
  claim boundary.
- `summary.json` — complete machine-readable results.
- `capture_summary.csv` — one row per capture.
- `position_summary.csv` — one row per condition/position.
- `obstacle_comparison.csv` — matched without-/with-obstacle comparison.
- `phase3_comparison.csv` — matched Phase 3 comparisons (below); header
  only when the dataset has no Phase 3 captures.
- `rssi_vs_distance.png` (Phase 1/2 only)
- `rssi_vs_angle.png` (Phase 1/2 only)
- `csi_amplitude_phase.png`
- `repeatability.png`
- `obstacle_effect.png`
- `phase3_comparison.png` (only when Phase 3 captures are present)

## Validation checks

The pipeline reports:

- Missing raw files or empty captures
- Valid captures below 200 packets
- Channel changes within a capture
- Metadata/packet channel mismatch
- Source MAC/BSSID mismatch
- Truncated CSI packets
- Firmware-reported dropped packets
- Phase 3 captures missing `receiver_x_m` / `vertical_separation_m`, or
  with transmitter/receiver X off the protocol v1.3 line/positions
- CSI length, channel, condition, and packet-count summaries

Invalid captures remain in the summaries. Baselines use valid captures only.

## Baselines

### RSSI log-distance model

Valid without-obstacle captures are fitted to:

```text
RSSI = RSSI_at_1m - 10 * path_loss_exponent * log10(distance)
```

Distance error is reported with leave-one-position-out validation: every
repeat at the test position is excluded from training. MAE, median absolute
error, p90 absolute error, maximum error, and RMSE are reported.

### CSI fingerprint model

Each capture is represented by its normalized mean CSI-amplitude profile,
mean RSSI, and log mean amplitude. A nearest-centroid classifier is evaluated
with leave-one-repeat-out validation at known positions.

The report includes exact-position accuracy and angle, distance, position,
and transmitter-X errors separately for each condition. Position grouping
includes receiver X position (and vertical separation), so Phase 3 captures
from the second receiver position are distinct fingerprint classes from the
same transmitter position at the first receiver position; Phase 1/2 captures
have no `receiver_x_m` and default to 0, so their grouping is unchanged.

This is a repeatability baseline at known positions. It is not unseen-position
generalisation, conventional multi-antenna AoA, or final-antenna validation.

### Obstacle comparison

For matched positions, the pipeline reports RSSI change in dB and the ratio of
mean CSI amplitude with and without the obstacle.

### Phase 3 comparison (protocol v1.3)

Phase 3 captures (`phase3_control`, `phase3_mixed_objects`; transmitter on
the single X line -1 to +1 m, receiver above at x=0 then shifted to x=+1 m)
are compared (valid captures only, like the baselines) in
`phase3_comparison.csv`, `summary.json`
(`phase3_comparison`), the report's Phase 3 section, and
`phase3_comparison.png`:

- `control_vs_mixed` — mixed-object minus uncovered control at matched
  transmitter X, same receiver position, same vertical separation: RSSI
  delta (dB), CSI amplitude ratio, packets per capture, packet yield
  (packets vs the nominal rate from capture duration and ping interval,
  when recorded), and usable-CSI fraction. Per protocol the control line
  exists only at receiver x=0.
- `receiver_position` — the same condition (per protocol
  `phase3_mixed_objects`) at the shifted receiver position minus the
  reference receiver position, at matched transmitter X. With no control
  line at the shifted position, this does not isolate the obstruction
  effect there.

Phase 3 `distance_m`/`angle_deg` are derived from the X line and are not
comparable with the Phase 1/2 polar geometry, so Phase 3 captures are
excluded from the RSSI-vs-distance/angle plots. Phase 3 evaluates
acquisition, mixed-object obstruction, and two-receiver-position
measurements only; it does not validate the D11 metasurface states
(W01-W08), the final antenna, or through-debris localization accuracy.

## Tests

```bash
python -m unittest discover -s tests -v
```

The analysis tests generate a simulated 36-capture Phase 1/2 dataset (27
without-obstacle and 9 with-obstacle captures) and a simulated 45-capture
Phase 3 dataset (control line at receiver x=0, mixed-object line at receiver
x=0 and x=+1 m, 3 repeats at each of the five transmitter X positions).
Simulated results must not be presented as measured evidence.

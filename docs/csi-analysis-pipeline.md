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
- `rssi_vs_distance.png`
- `rssi_vs_angle.png`
- `csi_amplitude_phase.png`
- `repeatability.png`
- `obstacle_effect.png`

## Validation checks

The pipeline reports:

- Missing raw files or empty captures
- Valid captures below 200 packets
- Channel changes within a capture
- Metadata/packet channel mismatch
- Source MAC/BSSID mismatch
- Truncated CSI packets
- Firmware-reported dropped packets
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

The report includes exact-position accuracy and angle, distance, and position
errors separately for without-obstacle and with-obstacle captures.

This is a repeatability baseline at known positions. It is not unseen-position
generalisation, conventional multi-antenna AoA, or final-antenna validation.

### Obstacle comparison

For matched positions, the pipeline reports RSSI change in dB and the ratio of
mean CSI amplitude with and without the obstacle.

## Tests

```bash
python -m unittest discover -s tests -v
```

The analysis test generates a simulated 36-capture dataset: 27
without-obstacle captures and 9 with-obstacle captures. Simulated results must
not be presented as measured evidence.

import csv
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(ROOT / "tools"))

from csi_analysis import run_analysis  # noqa: E402
from csi_logger import METADATA_FIELDS, PACKET_FIELDS  # noqa: E402


def write_synthetic_dataset(root: Path) -> None:
    rng = random.Random(7)
    metadata_rows = []
    positions = [
        (distance, angle)
        for distance in (1.0, 3.0, 5.0)
        for angle in (-30.0, 0.0, 30.0)
    ]
    captures = []
    for distance, angle in positions:
        for repeat in (1, 2, 3):
            captures.append(("without_obstacle", distance, angle, repeat))
    for distance, angle in [(3.0, -30.0), (3.0, 0.0), (3.0, 30.0)]:
        for repeat in (1, 2, 3):
            captures.append(("with_obstacle", distance, angle, repeat))

    for condition, distance, angle, repeat in captures:
        capture_id = (
            f"20261210_session01_{condition}_d{distance:.0f}_"
            f"a{angle:+.0f}_r{repeat:02d}"
        ).replace("+", "p").replace("-", "m")
        filename = capture_id + ".csv"
        obstacle_loss = 8.0 if condition == "with_obstacle" else 0.0
        rssi_mean = -42 - 22 * math.log10(distance) - obstacle_loss
        amplitude_scale = 55 / distance * (0.55 if condition == "with_obstacle" else 1.0)

        with (root / filename).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=PACKET_FIELDS)
            writer.writeheader()
            for packet_index in range(1, 221):
                csi = []
                for subcarrier in range(64):
                    amplitude = amplitude_scale * (
                        1 + 0.25 * math.sin(subcarrier / 6 + angle / 25)
                    )
                    phase = subcarrier / 8 + angle / 40 + packet_index / 200
                    imaginary = int(round(
                        amplitude * math.sin(phase) + rng.randint(-1, 1)))
                    real = int(round(
                        amplitude * math.cos(phase) + rng.randint(-1, 1)))
                    csi.extend([imaginary, real])
                row = {field: "" for field in PACKET_FIELDS}
                row.update({
                    "capture_id": capture_id,
                    "packet_index": packet_index,
                    "local_seq": packet_index,
                    "esp_time_us": packet_index * 50000,
                    "rx_timestamp_us": packet_index * 50000,
                    "rssi_dbm": round(rssi_mean + rng.uniform(-1, 1), 1),
                    "noise_floor_dbm": -92,
                    "channel": 6,
                    "secondary_channel": 0,
                    "rate": 11,
                    "bb_format": 2,
                    "sig_len": 120,
                    "dump_len": 116,
                    "rx_state": 0,
                    "source_mac": "aa:bb:cc:dd:ee:ff",
                    "destination_mac": "11:22:33:44:55:66",
                    "first_word_invalid": "false",
                    "rx_seq": packet_index,
                    "csi_len": len(csi),
                    "csi_truncated": "false",
                    "dropped_packets": 0,
                    "csi_json": json.dumps(csi),
                })
                writer.writerow(row)

        x_m = distance * math.sin(math.radians(angle))
        y_m = distance * math.cos(math.radians(angle))
        metadata = {field: "" for field in METADATA_FIELDS}
        metadata.update({
            "capture_id": capture_id,
            "protocol_version": "1.2",
            "session_id": "session01",
            "date_time_local": "2026-12-10T12:00:00",
            "grid": "polar",
            "condition": condition,
            "repeat": repeat,
            "distance_m": distance,
            "angle_deg": angle,
            "x_m": x_m,
            "y_m": y_m,
            "actual_x_m": x_m,
            "actual_y_m": y_m,
            "receiver_height_m": 1.0,
            "transmitter_height_m": 1.0,
            "transmitter_model": "simulated transmitter",
            "ssid": "SIMULATED",
            "bssid": "aa:bb:cc:dd:ee:ff",
            "channel": 6,
            "bandwidth_mhz": 20,
            "capture_duration_s": 20,
            "received_packets": 220,
            "valid_packets": 220,
            "invalid_packets": 0,
            "raw_data_file": filename,
            "valid": "true",
        })
        metadata_rows.append(metadata)

    with (root / "metadata.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=METADATA_FIELDS)
        writer.writeheader()
        writer.writerows(metadata_rows)


class CsiAnalysisTests(unittest.TestCase):
    def test_pipeline_outputs_and_baselines(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            output_dir = root / "results"
            data_dir.mkdir()
            write_synthetic_dataset(data_dir)

            result = run_analysis(data_dir, output_dir)

            self.assertEqual(result["validation"]["capture_count"], 36)
            self.assertEqual(result["validation"]["valid_capture_count"], 36)
            self.assertEqual(result["validation"]["issues"], [])
            self.assertTrue(result["rssi_distance_baseline"]["available"])
            self.assertLess(
                result["rssi_distance_baseline"]
                ["leave_one_position_out_distance_error_m"]["mae"],
                1.0,
            )
            fingerprint = result["csi_fingerprint_baseline"]["by_condition"]
            self.assertTrue(fingerprint["without_obstacle"]["available"])
            self.assertGreater(
                fingerprint["without_obstacle"]["exact_position_accuracy"], 0.8)
            self.assertEqual(len(result["obstacle_comparison"]), 3)
            self.assertTrue(all(
                row["rssi_delta_db"] < -5
                for row in result["obstacle_comparison"]
            ))
            for filename in [
                "capture_summary.csv",
                "position_summary.csv",
                "obstacle_comparison.csv",
                "summary.json",
                "report.md",
                "rssi_vs_distance.png",
                "rssi_vs_angle.png",
                "csi_amplitude_phase.png",
                "repeatability.png",
                "obstacle_effect.png",
            ]:
                self.assertTrue((output_dir / filename).exists(), filename)


if __name__ == "__main__":
    unittest.main()

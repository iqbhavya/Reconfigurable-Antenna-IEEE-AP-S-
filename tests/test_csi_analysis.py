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

from csi_analysis import position_key, run_analysis  # noqa: E402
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


def write_phase3_dataset(root: Path) -> None:
    """Simulated protocol v1.3 Phase 3 dataset (not measured evidence).

    Control line at receiver x=0, mixed-object line at receiver x=0, and
    the mixed-object line repeated at receiver x=+1 m; transmitter on the
    single X line -1..+1 m, 3 repeats each (45 captures). Mixed objects
    cost 6 dB RSSI, 40% CSI amplitude, and some packet yield.
    """
    rng = random.Random(11)
    metadata_rows = []
    plan = (
        [("phase3_control", 0.0, 240)]
        + [("phase3_mixed_objects", 0.0, 210)]
        + [("phase3_mixed_objects", 1.0, 210)]
    )
    for condition, receiver_x, packet_count in plan:
        for tx_x in (-1.0, -0.5, 0.0, 0.5, 1.0):
            for repeat in (1, 2, 3):
                capture_id = (
                    f"20261218_session01_{condition}_x{tx_x:+.1f}_"
                    f"rx{receiver_x:+.1f}_r{repeat:02d}"
                ).replace("+", "p").replace("-", "m").replace(".", "p")
                filename = capture_id + ".csv"
                mixed = condition == "phase3_mixed_objects"
                slant = math.hypot(tx_x - receiver_x, 1.0)
                rssi_mean = -38 - 14 * math.log10(slant) - (6.0 if mixed else 0.0)
                amplitude_scale = 50 / slant * (0.6 if mixed else 1.0)
                with (root / filename).open(
                        "w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=PACKET_FIELDS)
                    writer.writeheader()
                    for packet_index in range(1, packet_count + 1):
                        csi = []
                        for subcarrier in range(64):
                            # Absolute tx_x terms model room multipath:
                            # equal TX-RX offsets at different absolute
                            # positions are not identical in a real room.
                            amplitude = amplitude_scale * (
                                1 + 0.3 * math.sin(
                                    subcarrier / 5 + (tx_x - receiver_x) * 1.7
                                    + tx_x * 0.9))
                            phase = (subcarrier / 8 + (tx_x - receiver_x)
                                     + tx_x * 0.7 + packet_index / 200)
                            csi.extend([
                                int(round(amplitude * math.sin(phase)
                                          + rng.randint(-1, 1))),
                                int(round(amplitude * math.cos(phase)
                                          + rng.randint(-1, 1))),
                            ])
                        row = {field: "" for field in PACKET_FIELDS}
                        row.update({
                            "capture_id": capture_id,
                            "packet_index": packet_index,
                            "local_seq": packet_index,
                            "esp_time_us": packet_index * 50000,
                            "rx_timestamp_us": packet_index * 50000,
                            "rssi_dbm": round(rssi_mean + rng.uniform(-0.5, 0.5), 1),
                            "noise_floor_dbm": -92,
                            "channel": 6,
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
                metadata = {field: "" for field in METADATA_FIELDS}
                metadata.update({
                    "capture_id": capture_id,
                    "protocol_version": "1.3",
                    "session_id": "session01",
                    "date_time_local": "2026-12-18T12:00:00",
                    "grid": "cartesian",
                    "condition": condition,
                    "phase": "phase3",
                    "repeat": repeat,
                    "distance_m": abs(tx_x),
                    "angle_deg": math.degrees(math.atan2(tx_x, 0.0)) if tx_x else 0.0,
                    "x_m": tx_x,
                    "y_m": 0.0,
                    "actual_x_m": tx_x,
                    "actual_y_m": 0.0,
                    "receiver_x_m": receiver_x,
                    "vertical_separation_m": 1.0,
                    "receiver_height_m": 1.0,
                    "transmitter_height_m": 0.0,
                    "transmitter_model": "simulated transmitter",
                    "ssid": "SIMULATED",
                    "bssid": "aa:bb:cc:dd:ee:ff",
                    "channel": 6,
                    "bandwidth_mhz": 20,
                    "ping_interval_ms": 50,
                    "capture_duration_s": 20,
                    "received_packets": packet_count,
                    "valid_packets": packet_count,
                    "invalid_packets": 0,
                    "obstruction_material": "simulated mixed objects" if mixed else "",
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
            self.assertFalse(result["phase3_comparison"]["available"])
            self.assertEqual(result["phase3_comparison"]["rows"], [])
            self.assertTrue(all(
                row["rssi_delta_db"] < -5
                for row in result["obstacle_comparison"]
            ))
            for filename in [
                "capture_summary.csv",
                "position_summary.csv",
                "obstacle_comparison.csv",
                "phase3_comparison.csv",
                "summary.json",
                "report.md",
                "rssi_vs_distance.png",
                "rssi_vs_angle.png",
                "csi_amplitude_phase.png",
                "repeatability.png",
                "obstacle_effect.png",
            ]:
                self.assertTrue((output_dir / filename).exists(), filename)

    def test_position_key_separates_receiver_positions(self):
        base = {"condition": "phase3_mixed_objects", "distance_m": 0.5,
                 "angle_deg": 90.0, "x_m": 0.5, "y_m": 0.0,
                 "vertical_separation_m": 1.0}
        at_reference = dict(base, receiver_x_m=0.0)
        at_shifted = dict(base, receiver_x_m=1.0)
        self.assertNotEqual(position_key(at_reference),
                            position_key(at_shifted))
        # Phase 1/2 captures have no receiver_x_m: defaults to 0, so their
        # grouping matches an explicit receiver at x=0.
        legacy = {"condition": "without_obstacle", "distance_m": 3.0,
                  "angle_deg": 0.0, "x_m": 0.0, "y_m": 3.0}
        self.assertEqual(position_key(legacy),
                         position_key(dict(legacy, receiver_x_m=0.0)))

    def test_phase3_pipeline_outputs_and_comparisons(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            output_dir = root / "results"
            data_dir.mkdir()
            write_phase3_dataset(data_dir)

            result = run_analysis(data_dir, output_dir)

            self.assertEqual(result["validation"]["capture_count"], 45)
            self.assertEqual(result["validation"]["issues"], [])
            self.assertEqual(result["validation"]["phases"], {"phase3": 45})
            self.assertEqual(
                result["validation"]["receiver_x_positions_m"], [0.0, 1.0])

            # Mixed-object captures at the two receiver positions must not
            # merge: 5 TX positions x 2 receiver positions, 3 captures each.
            mixed_positions = [
                row for row in result["positions"]
                if row["condition"] == "phase3_mixed_objects"]
            self.assertEqual(len(mixed_positions), 10)
            self.assertTrue(all(row["captures"] == 3
                                for row in mixed_positions))
            self.assertEqual(
                {(row["x_m"], row["receiver_x_m"]) for row in mixed_positions},
                {(tx, rx) for tx in (-1.0, -0.5, 0.0, 0.5, 1.0)
                 for rx in (0.0, 1.0)})

            phase3 = result["phase3_comparison"]
            self.assertTrue(phase3["available"])
            control_vs_mixed = phase3["control_vs_mixed"]
            self.assertEqual(len(control_vs_mixed), 5)
            self.assertTrue(all(
                row["reference_receiver_x_m"] == 0.0
                and row["comparison_receiver_x_m"] == 0.0
                for row in control_vs_mixed))
            for row in control_vs_mixed:
                self.assertAlmostEqual(row["rssi_delta_db"], -6.0, delta=0.5)
                self.assertLess(row["amplitude_ratio"], 0.75)
                self.assertAlmostEqual(
                    row["packet_yield_ratio"], 210 / 240, delta=0.01)
                self.assertAlmostEqual(
                    row["packet_count_ratio"], 210 / 240, delta=0.01)
            self.assertAlmostEqual(
                phase3["aggregate"]["control_vs_mixed"]
                ["rssi_delta_db"]["mean"], -6.0, delta=0.5)

            receiver_position = phase3["receiver_position"]
            self.assertEqual(len(receiver_position), 5)
            self.assertTrue(all(
                row["reference_condition"] == "phase3_mixed_objects"
                and row["reference_receiver_x_m"] == 0.0
                and row["comparison_receiver_x_m"] == 1.0
                for row in receiver_position))
            # Transmitter nearest the shifted receiver gains RSSI; the
            # farthest loses it.
            by_tx = {row["tx_x_m"]: row for row in receiver_position}
            self.assertGreater(by_tx[1.0]["rssi_delta_db"], 0)
            self.assertLess(by_tx[-1.0]["rssi_delta_db"], 0)

            # Fingerprinting treats (TX x, receiver x) as distinct classes.
            fingerprint = result["csi_fingerprint_baseline"]["by_condition"]
            self.assertTrue(fingerprint["phase3_mixed_objects"]["available"])
            self.assertEqual(
                fingerprint["phase3_mixed_objects"]["tested_captures"], 30)
            self.assertGreater(
                fingerprint["phase3_mixed_objects"]
                ["exact_position_accuracy"], 0.8)
            self.assertIn("tx_x_error_m",
                          fingerprint["phase3_mixed_objects"])

            for filename in ["phase3_comparison.csv",
                             "phase3_comparison.png",
                             "summary.json", "report.md"]:
                self.assertTrue((output_dir / filename).exists(), filename)
            with (output_dir / "phase3_comparison.csv").open(
                    newline="", encoding="utf-8") as handle:
                csv_rows = list(csv.DictReader(handle))
            self.assertEqual(len(csv_rows), 10)
            self.assertEqual(
                {row["comparison_type"] for row in csv_rows},
                {"control_vs_mixed", "receiver_position"})
            report = (output_dir / "report.md").read_text(encoding="utf-8")
            self.assertIn("## Phase 3 mixed-object comparison", report)
            self.assertIn("D11", report)
            self.assertIn("W01-W08", report)
            summary = json.loads(
                (output_dir / "summary.json").read_text(encoding="utf-8"))
            self.assertTrue(summary["phase3_comparison"]["available"])


if __name__ == "__main__":
    unittest.main()

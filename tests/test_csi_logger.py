import csv
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from csi_logger import (  # noqa: E402
    CaptureResult,
    CaptureSpec,
    SessionConfig,
    capture_filename,
    collect_packets,
    parse_args,
    parse_firmware_line,
    phase_for_condition,
    simulated_lines,
    write_capture,
)


class CsiLoggerTests(unittest.TestCase):
    def test_parse_firmware_line(self):
        packet = parse_firmware_line('CSI_JSON:{"type":"csi","csi":[1,2]}')
        self.assertEqual(packet["csi"], [1, 2])
        self.assertIsNone(parse_firmware_line("boot log"))
        self.assertIsNone(parse_firmware_line("CSI_JSON:not-json"))

    def test_polar_filename(self):
        spec = CaptureSpec(
            session_id="session01",
            grid="polar",
            condition="without_obstacle",
            repeat=1,
            distance_m=3.0,
            angle_deg=30.0,
        )
        self.assertEqual(
            capture_filename(spec, datetime(2026, 12, 9)),
            "20261209_session01_without_obstacle_d3p0_a+30_r01.csv",
        )

    def test_cartesian_filename(self):
        spec = CaptureSpec(
            session_id="session01",
            grid="cartesian",
            condition="with_obstacle",
            repeat=2,
            x_m=-1.0,
            y_m=3.0,
        )
        self.assertEqual(
            capture_filename(spec, datetime(2026, 12, 9)),
            "20261209_session01_with_obstacle_x-1p0_y+3p0_r02.csv",
        )

    def test_simulated_capture_writes_raw_and_metadata(self):
        config = SessionConfig(
            session_id="session01",
            grid="polar",
            ssid="SIMULATED",
            bssid="aa:bb:cc:dd:ee:ff",
            channel=6,
            transmitter_model="simulated transmitter",
        )
        result = collect_packets(simulated_lines(packet_count=240), config, 20.0)
        result.spec = CaptureSpec(
            session_id="session01",
            grid="polar",
            condition="without_obstacle",
            repeat=1,
            distance_m=3.0,
            angle_deg=30.0,
        )
        result.started_at = datetime(2026, 12, 9, 12, 0, 0)

        self.assertEqual(result.received_packets, 240)
        self.assertEqual(result.valid_packets, 240)
        self.assertTrue(result.is_valid)

        with tempfile.TemporaryDirectory() as tmp:
            raw_path = write_capture(result, config, Path(tmp))
            self.assertTrue(raw_path.exists())
            with raw_path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 240)
            self.assertEqual(len(json.loads(rows[0]["csi_json"])), 128)

            with (Path(tmp) / "metadata.csv").open(
                newline="", encoding="utf-8"
            ) as handle:
                metadata = list(csv.DictReader(handle))
            self.assertEqual(len(metadata), 1)
            self.assertEqual(metadata[0]["valid"], "true")
            self.assertEqual(metadata[0]["valid_packets"], "240")
            self.assertEqual(metadata[0]["x_m"], "1.500")
            self.assertEqual(metadata[0]["y_m"], "2.598")

    def test_phase_mapping_and_condition_choices(self):
        self.assertEqual(phase_for_condition("without_obstacle"), "phase1")
        self.assertEqual(phase_for_condition("with_obstacle"), "phase2")
        self.assertEqual(phase_for_condition("phase3_control"), "phase3")
        self.assertEqual(
            phase_for_condition("phase3_mixed_objects"), "phase3")
        args = parse_args([
            "--simulate", "--condition", "phase3_mixed_objects",
            "--x", "-0.5", "--receiver-x", "1.0",
            "--vertical-separation", "1.2",
        ])
        self.assertEqual(args.condition, "phase3_mixed_objects")
        self.assertEqual(args.receiver_x, 1.0)
        self.assertEqual(args.vertical_separation, 1.2)

    def test_phase3_filename_includes_receiver_x(self):
        spec = CaptureSpec(
            session_id="session01",
            grid="cartesian",
            condition="phase3_mixed_objects",
            repeat=2,
            x_m=-0.5,
            y_m=0.0,
            receiver_x_m=1.0,
            vertical_separation_m=1.0,
        )
        self.assertEqual(
            capture_filename(spec, datetime(2026, 12, 18)),
            "20261218_session01_phase3_mixed_objects_"
            "x-0p5_y+0p0_rx+1p0_r02.csv",
        )

    def test_simulated_phase3_capture_writes_metadata(self):
        config = SessionConfig(
            session_id="session01",
            grid="polar",
            ssid="SIMULATED",
            bssid="aa:bb:cc:dd:ee:ff",
            channel=6,
            transmitter_model="simulated transmitter",
            obstruction_material="brick, wood, cardboard",
            obstruction_thickness="approx 0.20 m",
            obstruction_dimensions="0.8 x 0.8 m coverage",
            obstruction_position="covering transmitter, fixed arrangement",
        )
        result = collect_packets(simulated_lines(packet_count=240), config, 20.0)
        result.spec = CaptureSpec(
            session_id="session01",
            grid="cartesian",
            condition="phase3_mixed_objects",
            repeat=1,
            x_m=0.5,
            y_m=0.0,
            receiver_x_m=1.0,
            vertical_separation_m=1.0,
        )
        result.started_at = datetime(2026, 12, 18, 12, 0, 0)
        with tempfile.TemporaryDirectory() as tmp:
            raw_path = write_capture(result, config, Path(tmp))
            self.assertTrue(raw_path.exists())
            with (Path(tmp) / "metadata.csv").open(
                newline="", encoding="utf-8"
            ) as handle:
                metadata = list(csv.DictReader(handle))
            self.assertEqual(metadata[0]["phase"], "phase3")
            self.assertEqual(metadata[0]["condition"], "phase3_mixed_objects")
            self.assertEqual(metadata[0]["receiver_x_m"], "1.000")
            self.assertEqual(metadata[0]["vertical_separation_m"], "1.000")
            self.assertEqual(
                metadata[0]["obstruction_material"],
                "brick, wood, cardboard")
            self.assertEqual(metadata[0]["protocol_version"], "1.3")

    def test_old_metadata_header_is_migrated(self):
        config = SessionConfig(
            session_id="session01", ssid="SIMULATED",
            bssid="aa:bb:cc:dd:ee:ff", channel=6)
        result = collect_packets(simulated_lines(packet_count=240), config, 20.0)
        result.spec = CaptureSpec(
            session_id="session01", grid="polar",
            condition="without_obstacle", repeat=1,
            distance_m=3.0, angle_deg=0.0)
        result.started_at = datetime(2026, 12, 18, 12, 0, 0)
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "metadata.csv"
            old.write_text(
                "capture_id,condition,raw_data_file\n"
                "old1,without_obstacle,old1.csv\n", encoding="utf-8")
            write_capture(result, config, Path(tmp))
            with old.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["phase"], "phase1")
            self.assertEqual(rows[1]["phase"], "phase1")

    def test_wrong_channel_is_invalid(self):
        config = SessionConfig(
            session_id="session01",
            bssid="aa:bb:cc:dd:ee:ff",
            channel=1,
        )
        result = collect_packets(simulated_lines(packet_count=10, channel=6),
                                 config, 20.0)
        self.assertEqual(result.valid_packets, 0)
        self.assertEqual(result.invalid_packets, 10)
        self.assertFalse(result.is_valid)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Host logger for the ESP32-C6 CSI receiver.

The firmware streams one JSON object per line over USB serial, prefixed with
CSI_JSON: or STATUS_JSON:. This logger labels each capture, saves raw packet
data to CSV, and appends one row per capture to metadata.csv.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator, Optional


PROTOCOL_VERSION = "1.3"
DEFAULT_BAUD = 921600
DEFAULT_DURATION_S = 20.0
DEFAULT_SETTLE_S = 5.0
MIN_VALID_PACKETS = 200

CONDITIONS = [
    "without_obstacle",
    "with_obstacle",
    "phase3_control",
    "phase3_mixed_objects",
]
PHASE_BY_CONDITION = {
    "without_obstacle": "phase1",
    "with_obstacle": "phase2",
    "phase3_control": "phase3",
    "phase3_mixed_objects": "phase3",
}
PHASE3_CONDITIONS = {"phase3_control", "phase3_mixed_objects"}
OBSTRUCTED_CONDITIONS = {"with_obstacle", "phase3_mixed_objects"}


def phase_for_condition(condition: str) -> str:
    return PHASE_BY_CONDITION.get(condition, "")

PACKET_FIELDS = [
    "capture_id",
    "packet_index",
    "host_time_iso",
    "local_seq",
    "esp_time_us",
    "rx_timestamp_us",
    "rssi_dbm",
    "noise_floor_dbm",
    "channel",
    "secondary_channel",
    "rate",
    "bb_format",
    "sig_len",
    "dump_len",
    "rx_state",
    "source_mac",
    "destination_mac",
    "first_word_invalid",
    "rx_seq",
    "csi_len",
    "csi_truncated",
    "dropped_packets",
    "csi_json",
]

METADATA_FIELDS = [
    "capture_id",
    "protocol_version",
    "session_id",
    "date_time_local",
    "timezone",
    "grid",
    "condition",
    "phase",
    "repeat",
    "distance_m",
    "angle_deg",
    "x_m",
    "y_m",
    "actual_x_m",
    "actual_y_m",
    "receiver_x_m",
    "vertical_separation_m",
    "receiver_height_m",
    "transmitter_height_m",
    "receiver_orientation",
    "transmitter_orientation",
    "transmitter_model",
    "ssid",
    "bssid",
    "channel",
    "bandwidth_mhz",
    "packet_generation",
    "ping_interval_ms",
    "capture_duration_s",
    "received_packets",
    "valid_packets",
    "invalid_packets",
    "dropped_packets_reported",
    "obstruction_material",
    "obstruction_thickness",
    "obstruction_dimensions",
    "obstruction_position",
    "raw_data_file",
    "valid",
    "validity_notes",
    "disturbance_notes",
]


@dataclass
class CaptureSpec:
    session_id: str
    grid: str
    condition: str
    repeat: int
    distance_m: Optional[float] = None
    angle_deg: Optional[float] = None
    x_m: Optional[float] = None
    y_m: Optional[float] = None
    receiver_x_m: Optional[float] = None
    vertical_separation_m: Optional[float] = None

    @property
    def phase(self) -> str:
        return phase_for_condition(self.condition)

    @property
    def coordinates(self) -> tuple[float, float]:
        if self.grid == "polar":
            if self.distance_m is None or self.angle_deg is None:
                raise ValueError("Polar captures require distance_m and angle_deg")
            theta = math.radians(self.angle_deg)
            return self.distance_m * math.sin(theta), self.distance_m * math.cos(theta)
        if self.x_m is None or self.y_m is None:
            raise ValueError("Cartesian captures require x_m and y_m")
        return self.x_m, self.y_m

    @property
    def derived_distance_angle(self) -> tuple[float, float]:
        if self.grid == "polar":
            assert self.distance_m is not None and self.angle_deg is not None
            return self.distance_m, self.angle_deg
        x_m, y_m = self.coordinates
        return math.hypot(x_m, y_m), math.degrees(math.atan2(x_m, y_m))


@dataclass
class SessionConfig:
    session_id: str
    grid: str = "polar"
    receiver_height_m: float = 1.0
    transmitter_height_m: float = 1.0
    receiver_orientation: str = "fixed; front facing +Y"
    transmitter_orientation: str = "fixed"
    transmitter_model: str = ""
    ssid: str = ""
    bssid: str = ""
    channel: Optional[int] = None
    bandwidth_mhz: int = 20
    packet_generation: str = "ESP32-C6 ICMP ping to gateway"
    ping_interval_ms: int = 50
    obstruction_material: str = ""
    obstruction_thickness: str = ""
    obstruction_dimensions: str = ""
    obstruction_position: str = "midway, perpendicular to direct path where practical"


@dataclass
class CaptureResult:
    spec: CaptureSpec
    packets: list[dict] = field(default_factory=list)
    received_packets: int = 0
    valid_packets: int = 0
    invalid_packets: int = 0
    dropped_packets_reported: int = 0
    started_at: datetime = field(default_factory=datetime.now)
    duration_s: float = DEFAULT_DURATION_S
    validity_notes: str = ""
    disturbance_notes: str = ""

    @property
    def is_valid(self) -> bool:
        return self.valid_packets >= MIN_VALID_PACKETS and not self.validity_notes


def parse_firmware_line(line: str) -> Optional[dict]:
    """Parse one firmware serial line. Non-JSON boot/log lines return None."""
    line = line.strip()
    for prefix in ("CSI_JSON:", "STATUS_JSON:"):
        if line.startswith(prefix):
            try:
                value = json.loads(line[len(prefix) :])
            except json.JSONDecodeError:
                return None
            return value if isinstance(value, dict) else None
    return None


def format_number_for_filename(value: float) -> str:
    text = f"{value:.1f}"
    return text.replace("-", "m").replace(".", "p")


def capture_filename(spec: CaptureSpec, when: Optional[datetime] = None) -> str:
    when = when or datetime.now()
    date = when.strftime("%Y%m%d")
    condition = spec.condition.replace("-", "_")
    if spec.grid == "polar":
        if spec.distance_m is None or spec.angle_deg is None:
            raise ValueError("Polar captures require distance_m and angle_deg")
        position = (
            f"d{format_number_for_filename(spec.distance_m)}_"
            f"a{spec.angle_deg:+03.0f}"
        )
    elif spec.grid == "cartesian":
        if spec.x_m is None or spec.y_m is None:
            raise ValueError("Cartesian captures require x_m and y_m")
        x_sign = "+" if spec.x_m >= 0 else "-"
        y_sign = "+" if spec.y_m >= 0 else "-"
        position = (
            f"x{x_sign}{format_number_for_filename(abs(spec.x_m))}_"
            f"y{y_sign}{format_number_for_filename(abs(spec.y_m))}"
        )
    else:
        raise ValueError(f"Unknown grid: {spec.grid}")
    if spec.condition in PHASE3_CONDITIONS:
        receiver_x = spec.receiver_x_m if spec.receiver_x_m is not None else 0.0
        rx_sign = "+" if receiver_x >= 0 else "-"
        position += (
            f"_rx{rx_sign}{format_number_for_filename(abs(receiver_x))}"
        )
    return (
        f"{date}_{spec.session_id}_{condition}_{position}_r{spec.repeat:02d}.csv"
    )


def packet_is_valid(packet: dict, config: SessionConfig) -> bool:
    if packet.get("type") != "csi":
        return False
    csi = packet.get("csi")
    if not isinstance(csi, list) or len(csi) == 0:
        return False
    if packet.get("csi_truncated"):
        return False
    if packet.get("rx_state", 0) != 0:
        return False
    if config.channel is not None and packet.get("channel") != config.channel:
        return False
    if config.bssid:
        source = str(packet.get("source_mac", "")).lower()
        if source != config.bssid.lower():
            return False
    return True


def collect_packets(
    lines: Iterable[str],
    config: SessionConfig,
    duration_s: float,
    deadline: Optional[float] = None,
) -> CaptureResult:
    """Collect packets from an iterable of serial lines.

    For live serial input, the caller supplies a generator that stops at the
    deadline. For replay/simulation, all supplied lines are consumed.
    """
    result = CaptureResult(
        spec=CaptureSpec(session_id=config.session_id, grid=config.grid,
                           condition="without_obstacle", repeat=1),
        duration_s=duration_s,
    )
    for line in lines:
        if deadline is not None and time.monotonic() >= deadline:
            break
        packet = parse_firmware_line(line)
        if packet is None or packet.get("type") != "csi":
            continue
        result.received_packets += 1
        result.dropped_packets_reported = max(
            result.dropped_packets_reported,
            int(packet.get("dropped_packets", 0) or 0),
        )
        if packet_is_valid(packet, config):
            result.valid_packets += 1
            result.packets.append(packet)
        else:
            result.invalid_packets += 1
    if result.valid_packets < MIN_VALID_PACKETS:
        result.validity_notes = (
            f"Only {result.valid_packets} valid packets; "
            f"protocol target is at least {MIN_VALID_PACKETS}."
        )
    return result


def write_capture(
    result: CaptureResult,
    config: SessionConfig,
    output_dir: Path,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = capture_filename(result.spec, result.started_at)
    raw_path = output_dir / filename
    if raw_path.exists():
        raise FileExistsError(
            f"{raw_path} already exists. Change the session/repeat or move the old file."
        )

    capture_id = raw_path.stem
    with raw_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=PACKET_FIELDS)
        writer.writeheader()
        for index, packet in enumerate(result.packets, start=1):
            row = {field_name: packet.get(field_name, "") for field_name in PACKET_FIELDS}
            row["capture_id"] = capture_id
            row["packet_index"] = index
            row["host_time_iso"] = packet.get("_host_time_iso", "")
            row["csi_json"] = json.dumps(packet.get("csi", []), separators=(",", ":"))
            writer.writerow(row)

    x_m, y_m = result.spec.coordinates
    distance_m, angle_deg = result.spec.derived_distance_angle
    metadata = {
        "capture_id": capture_id,
        "protocol_version": PROTOCOL_VERSION,
        "session_id": config.session_id,
        "date_time_local": result.started_at.isoformat(timespec="seconds"),
        "timezone": str(result.started_at.astimezone().tzinfo or ""),
        "grid": result.spec.grid,
        "condition": result.spec.condition,
        "phase": result.spec.phase,
        "repeat": result.spec.repeat,
        "distance_m": f"{distance_m:.3f}",
        "angle_deg": f"{angle_deg:.2f}",
        "x_m": f"{x_m:.3f}",
        "y_m": f"{y_m:.3f}",
        "actual_x_m": f"{x_m:.3f}",
        "actual_y_m": f"{y_m:.3f}",
        "receiver_x_m": (
            f"{result.spec.receiver_x_m:.3f}"
            if result.spec.receiver_x_m is not None else ""
        ),
        "vertical_separation_m": (
            f"{result.spec.vertical_separation_m:.3f}"
            if result.spec.vertical_separation_m is not None else ""
        ),
        "receiver_height_m": config.receiver_height_m,
        "transmitter_height_m": config.transmitter_height_m,
        "receiver_orientation": config.receiver_orientation,
        "transmitter_orientation": config.transmitter_orientation,
        "transmitter_model": config.transmitter_model,
        "ssid": config.ssid,
        "bssid": config.bssid,
        "channel": config.channel if config.channel is not None else "",
        "bandwidth_mhz": config.bandwidth_mhz,
        "packet_generation": config.packet_generation,
        "ping_interval_ms": config.ping_interval_ms,
        "capture_duration_s": result.duration_s,
        "received_packets": result.received_packets,
        "valid_packets": result.valid_packets,
        "invalid_packets": result.invalid_packets,
        "dropped_packets_reported": result.dropped_packets_reported,
        "obstruction_material": (
            config.obstruction_material
            if result.spec.condition in OBSTRUCTED_CONDITIONS else ""
        ),
        "obstruction_thickness": (
            config.obstruction_thickness
            if result.spec.condition in OBSTRUCTED_CONDITIONS else ""
        ),
        "obstruction_dimensions": (
            config.obstruction_dimensions
            if result.spec.condition in OBSTRUCTED_CONDITIONS else ""
        ),
        "obstruction_position": (
            config.obstruction_position
            if result.spec.condition in OBSTRUCTED_CONDITIONS else ""
        ),
        "raw_data_file": filename,
        "valid": str(result.is_valid).lower(),
        "validity_notes": result.validity_notes,
        "disturbance_notes": result.disturbance_notes,
    }

    metadata_path = output_dir / "metadata.csv"
    if metadata_path.exists():
        with metadata_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            existing_fields = reader.fieldnames or []
            if existing_fields != METADATA_FIELDS:
                existing_rows = list(reader)
                with metadata_path.open("w", newline="", encoding="utf-8") as out:
                    migration_writer = csv.DictWriter(
                        out, fieldnames=METADATA_FIELDS, extrasaction="ignore")
                    migration_writer.writeheader()
                    for row in existing_rows:
                        row.setdefault(
                            "phase", phase_for_condition(row.get("condition", "")))
                        migration_writer.writerow(row)
    write_header = not metadata_path.exists()
    with metadata_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=METADATA_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow(metadata)
    return raw_path


def simulated_lines(packet_count: int = 240, channel: int = 6,
                    bssid: str = "aa:bb:cc:dd:ee:ff") -> Iterator[str]:
    rng = random.Random(42)
    yield (
        'STATUS_JSON:{"type":"status","state":"connected","ssid":"SIMULATED",'
        f'"bssid":"{bssid}","channel":{channel},"rssi_dbm":-48,'
        '"ip":"192.168.1.50","gateway":"192.168.1.1","ping_interval_ms":50}'
    )
    for seq in range(1, packet_count + 1):
        csi = []
        for subcarrier in range(64):
            amplitude = 28 + 10 * math.sin(subcarrier / 7.0 + seq / 30.0)
            phase = subcarrier / 9.0 + seq / 80.0
            imaginary = int(round(amplitude * math.sin(phase) + rng.randint(-2, 2)))
            real = int(round(amplitude * math.cos(phase) + rng.randint(-2, 2)))
            csi.extend([imaginary, real])
        packet = {
            "type": "csi",
            "local_seq": seq,
            "esp_time_us": seq * 50_000,
            "rx_timestamp_us": seq * 50_000,
            "rssi_dbm": -48 + rng.randint(-2, 2),
            "noise_floor_dbm": -92,
            "channel": channel,
            "secondary_channel": 0,
            "rate": 11,
            "bb_format": 2,
            "sig_len": 120,
            "dump_len": 116,
            "rx_state": 0,
            "source_mac": bssid,
            "destination_mac": "11:22:33:44:55:66",
            "first_word_invalid": False,
            "rx_seq": seq,
            "csi_len": len(csi),
            "csi_truncated": False,
            "dropped_packets": 0,
            "csi": csi,
        }
        yield "CSI_JSON:" + json.dumps(packet, separators=(",", ":"))


def serial_lines(port: str, baud: int, deadline: float) -> Iterator[str]:
    try:
        import serial  # type: ignore
    except ImportError as exc:
        raise SystemExit(
            "pyserial is not installed. Run: python -m pip install -r tools/requirements.txt"
        ) from exc

    with serial.Serial(port, baud, timeout=0.25) as connection:
        while time.monotonic() < deadline:
            raw = connection.readline()
            if not raw:
                continue
            yield raw.decode("utf-8", errors="replace")


def prompt_text(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{label}{suffix}: ").strip()
    return value or default


def prompt_float(label: str, default: float) -> float:
    while True:
        value = prompt_text(label, str(default))
        try:
            return float(value)
        except ValueError:
            print("Enter a number.")


def prompt_int(label: str, default: int) -> int:
    while True:
        value = prompt_text(label, str(default))
        try:
            return int(value)
        except ValueError:
            print("Enter an integer.")


def build_session_config(args: argparse.Namespace) -> SessionConfig:
    config = SessionConfig(
        session_id=args.session,
        grid=args.grid,
        transmitter_model=args.transmitter_model or "",
        ssid=args.ssid or "",
        bssid=(args.bssid or "").lower(),
        channel=args.channel,
        ping_interval_ms=args.ping_interval_ms,
    )
    if args.simulate:
        config.ssid = config.ssid or "SIMULATED"
        config.bssid = config.bssid or "aa:bb:cc:dd:ee:ff"
        config.channel = config.channel or 6
        config.transmitter_model = config.transmitter_model or "simulated transmitter"
        config.obstruction_material = (
            config.obstruction_material or "simulated mixed objects")
        config.obstruction_thickness = (
            config.obstruction_thickness or "simulated")
        config.obstruction_dimensions = (
            config.obstruction_dimensions or "simulated")
        config.obstruction_position = "covering transmitter (simulated)"
        return config

    print("\nSession setup")
    config.transmitter_model = prompt_text(
        "Transmitter model (phone/router)", config.transmitter_model)
    config.ssid = prompt_text("SSID", config.ssid)
    config.bssid = prompt_text("BSSID / transmitter MAC", config.bssid).lower()
    channel_text = prompt_text(
        "Fixed Wi-Fi channel", "" if config.channel is None else str(config.channel))
    config.channel = int(channel_text) if channel_text else None
    config.receiver_height_m = prompt_float("Receiver height (m)", 1.0)
    config.transmitter_height_m = prompt_float("Transmitter height (m)", 1.0)
    config.receiver_orientation = prompt_text(
        "Receiver orientation", config.receiver_orientation)
    config.transmitter_orientation = prompt_text(
        "Transmitter orientation", config.transmitter_orientation)
    return config


def prompt_capture_spec(config: SessionConfig) -> Optional[CaptureSpec]:
    print("\nNext capture (type q at condition to finish)")
    while True:
        condition = prompt_text(
            "Condition: without_obstacle, with_obstacle, "
            "phase3_control or phase3_mixed_objects",
            "without_obstacle")
        if condition.lower() in {"q", "quit", "exit"}:
            return None
        if condition in CONDITIONS:
            break
        print("Enter one of: " + ", ".join(CONDITIONS) + ".")

    if condition == "phase3_mixed_objects":
        config.obstruction_material = prompt_text(
            "Mixed objects (materials/objects used)",
            config.obstruction_material)
        config.obstruction_thickness = prompt_text(
            "Mixed-object layer thickness", config.obstruction_thickness)
        config.obstruction_dimensions = prompt_text(
            "Mixed-object coverage dimensions",
            config.obstruction_dimensions)
        config.obstruction_position = prompt_text(
            "Mixed-object position/coverage",
            "covering transmitter, fixed arrangement")
    elif condition == "with_obstacle" and not config.obstruction_material:
        config.obstruction_material = prompt_text("Obstruction material")
        config.obstruction_thickness = prompt_text("Obstruction thickness")
        config.obstruction_dimensions = prompt_text("Obstruction dimensions")
        config.obstruction_position = prompt_text(
            "Obstruction position", config.obstruction_position)

    repeat = prompt_int("Repeat number", 1)
    if condition in PHASE3_CONDITIONS:
        transmitter_x = prompt_float(
            "Transmitter X position (m; single line, no XY grid)", 0.0)
        receiver_x = prompt_float("Receiver X position (m)", 0.0)
        vertical_separation = prompt_float(
            "Vertical separation receiver-to-transmitter (m)", 1.0)
        return CaptureSpec(
            session_id=config.session_id,
            grid="cartesian",
            condition=condition,
            repeat=repeat,
            x_m=transmitter_x,
            y_m=0.0,
            receiver_x_m=receiver_x,
            vertical_separation_m=vertical_separation,
        )
    if config.grid == "polar":
        distance = prompt_float("Distance (m)", 3.0)
        angle = prompt_float("Angle (degrees; + is receiver right)", 0.0)
        return CaptureSpec(
            session_id=config.session_id,
            grid=config.grid,
            condition=condition,
            repeat=repeat,
            distance_m=distance,
            angle_deg=angle,
        )
    x_m = prompt_float("X position (m; + is receiver right)", 0.0)
    y_m = prompt_float("Y position (m; forward from receiver)", 3.0)
    return CaptureSpec(
        session_id=config.session_id,
        grid=config.grid,
        condition=condition,
        repeat=repeat,
        x_m=x_m,
        y_m=y_m,
    )


def run_capture(args: argparse.Namespace, config: SessionConfig,
                spec: CaptureSpec) -> CaptureResult:
    if args.settle > 0 and not args.simulate:
        print(f"Settling for {args.settle:g} seconds. Keep the path clear...")
        time.sleep(args.settle)

    print(f"Capturing for {args.duration:g} seconds...")
    started_at = datetime.now()
    if args.simulate:
        lines: Iterable[str] = simulated_lines(
            packet_count=args.simulated_packets,
            channel=config.channel or 6,
            bssid=config.bssid or "aa:bb:cc:dd:ee:ff",
        )
        result = collect_packets(lines, config, args.duration)
    elif args.input_file:
        lines = Path(args.input_file).read_text(encoding="utf-8").splitlines()
        result = collect_packets(lines, config, args.duration)
    else:
        deadline = time.monotonic() + args.duration
        result = collect_packets(
            serial_lines(args.port, args.baud, deadline),
            config,
            args.duration,
            deadline=deadline,
        )
    result.spec = spec
    result.started_at = started_at
    return result


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ESP32-C6 CSI host logger")
    parser.add_argument("--port", help="Serial port, for example COM5 or /dev/ttyACM0")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD)
    parser.add_argument("--output-dir", default="data/raw")
    parser.add_argument("--session", default="session01")
    parser.add_argument("--grid", choices=["polar", "cartesian"], default="polar")
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION_S)
    parser.add_argument("--settle", type=float, default=DEFAULT_SETTLE_S)
    parser.add_argument("--transmitter-model")
    parser.add_argument("--ssid")
    parser.add_argument("--bssid")
    parser.add_argument("--channel", type=int)
    parser.add_argument("--ping-interval-ms", type=int, default=50)
    parser.add_argument("--simulate", action="store_true",
                        help="Generate synthetic CSI instead of reading serial")
    parser.add_argument("--simulated-packets", type=int, default=240)
    parser.add_argument("--input-file",
                        help="Replay firmware serial lines from a text file")
    parser.add_argument("--once", action="store_true",
                        help="Record one capture and exit")
    parser.add_argument("--condition",
                        choices=CONDITIONS,
                        default="without_obstacle")
    parser.add_argument("--receiver-x", type=float, default=0.0,
                        help="Phase 3 receiver X position in metres")
    parser.add_argument("--vertical-separation", type=float, default=1.0,
                        help="Phase 3 vertical separation in metres")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--distance", type=float, default=3.0)
    parser.add_argument("--angle", type=float, default=0.0)
    parser.add_argument("--x", type=float, default=0.0)
    parser.add_argument("--y", type=float, default=3.0)
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    if not args.simulate and not args.input_file and not args.port:
        print("Provide --port, or use --simulate / --input-file for testing.",
              file=sys.stderr)
        return 2

    config = build_session_config(args)
    output_dir = Path(args.output_dir)

    while True:
        if args.once or args.simulate or args.input_file:
            is_phase3 = args.condition in PHASE3_CONDITIONS
            spec = CaptureSpec(
                session_id=config.session_id,
                grid="cartesian" if is_phase3 else config.grid,
                condition=args.condition,
                repeat=args.repeat,
                distance_m=(
                    args.distance
                    if config.grid == "polar" and not is_phase3 else None),
                angle_deg=(
                    args.angle
                    if config.grid == "polar" and not is_phase3 else None),
                x_m=args.x if config.grid == "cartesian" or is_phase3 else None,
                y_m=0.0 if is_phase3 else (
                    args.y if config.grid == "cartesian" else None),
                receiver_x_m=args.receiver_x if is_phase3 else None,
                vertical_separation_m=(
                    args.vertical_separation if is_phase3 else None),
            )
        else:
            spec = prompt_capture_spec(config)
            if spec is None:
                break

        result = run_capture(args, config, spec)
        if not args.simulate and not args.input_file:
            result.disturbance_notes = prompt_text(
                "Disturbance notes (blank if none)", "")
            if result.disturbance_notes:
                result.validity_notes = (
                    (result.validity_notes + " " if result.validity_notes else "")
                    + "Disturbance reported; review before analysis."
                )

        raw_path = write_capture(result, config, output_dir)
        print(
            f"Saved {raw_path} | received={result.received_packets} "
            f"valid={result.valid_packets} invalid={result.invalid_packets} "
            f"valid_capture={str(result.is_valid).lower()}"
        )
        if result.validity_notes:
            print(f"Validity note: {result.validity_notes}")

        if args.once or args.simulate or args.input_file:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

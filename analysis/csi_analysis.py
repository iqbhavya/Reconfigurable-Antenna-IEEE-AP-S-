#!/usr/bin/env python3
"""Analyse ESP32-C6 CSI captures produced by tools/csi_logger.py.

Inputs are a directory containing metadata.csv and one raw packet CSV per
capture. Outputs are capture/position summaries, validation results,
preliminary RSSI and CSI-fingerprint baselines, plots, and a Markdown report.

The baselines are deliberately simple and interpretable. They are preliminary
evidence for the proposal, not final-antenna localization validation.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable, Optional

import numpy as np


PHASE3_CONDITIONS = {"phase3_control", "phase3_mixed_objects"}
PHASE_BY_CONDITION = {
    "without_obstacle": "phase1",
    "with_obstacle": "phase2",
    "phase3_control": "phase3",
    "phase3_mixed_objects": "phase3",
}
# Protocol v1.3, Section 5.3: single transmitter line, receiver at x=0 then
# shifted to x=+1 m.
PHASE3_TX_X_M = (-1.0, -0.5, 0.0, 0.5, 1.0)
PHASE3_RECEIVER_X_M = (0.0, 1.0)
PHASE3_CLAIM_BOUNDARY = (
    "Phase 3 evaluates CSI/RSSI acquisition, mixed-object obstruction "
    "effect, and measurements from two known receiver positions only. It "
    "does not validate the D11 metasurface states (W01-W08), the final "
    "antenna, or through-debris localization accuracy."
)


def parse_float(value, default=np.nan):
    try:
        if value in ("", None):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_int(value, default=0):
    try:
        if value in ("", None):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def parse_bool(value):
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def finite_stats(values: Iterable[float]) -> dict:
    array = np.asarray(list(values), dtype=float)
    array = array[np.isfinite(array)]
    if array.size == 0:
        return {"count": 0, "mean": None, "median": None, "std": None,
                "min": None, "max": None, "p90": None}
    return {
        "count": int(array.size),
        "mean": float(np.mean(array)),
        "median": float(np.median(array)),
        "std": float(np.std(array)),
        "min": float(np.min(array)),
        "max": float(np.max(array)),
        "p90": float(np.percentile(array, 90)),
    }


def error_metrics(errors: Iterable[float]) -> dict:
    array = np.asarray(list(errors), dtype=float)
    array = array[np.isfinite(array)]
    if array.size == 0:
        return {"count": 0, "mae": None, "median": None, "p90": None,
                "max": None, "rmse": None}
    absolute = np.abs(array)
    return {
        "count": int(array.size),
        "mae": float(np.mean(absolute)),
        "median": float(np.median(absolute)),
        "p90": float(np.percentile(absolute, 90)),
        "max": float(np.max(absolute)),
        "rmse": float(np.sqrt(np.mean(array ** 2))),
    }


def _rounded(value, digits: int, default: float = 0.0) -> float:
    """Round a possibly-missing coordinate for use in a grouping key."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return round(number, digits) if math.isfinite(number) else default


def receiver_x_m(capture: dict) -> float:
    """Receiver X position; Phase 1/2 metadata leaves it blank, meaning 0."""
    return _rounded(capture.get("receiver_x_m"), 3, default=0.0)


def position_key(capture: dict) -> tuple:
    # Receiver position and vertical separation are part of the geometry:
    # Phase 3 repeats the same transmitter line from a second receiver
    # position, and those captures must never merge with the first position
    # in position summaries or fingerprint centroids. Phase 1/2 captures
    # have no receiver_x_m / vertical_separation_m, so both default to 0
    # and their grouping is unchanged.
    return (
        capture["condition"],
        _rounded(capture.get("distance_m"), 3),
        _rounded(capture.get("angle_deg"), 2),
        _rounded(capture.get("x_m"), 3),
        _rounded(capture.get("y_m"), 3),
        receiver_x_m(capture),
        _rounded(capture.get("vertical_separation_m"), 3),
    )


def load_dataset(data_dir: Path) -> list[dict]:
    metadata_path = data_dir / "metadata.csv"
    if not metadata_path.exists():
        raise FileNotFoundError(f"metadata.csv not found in {data_dir}")

    captures = []
    with metadata_path.open(newline="", encoding="utf-8") as handle:
        metadata_rows = list(csv.DictReader(handle))

    for metadata in metadata_rows:
        raw_name = metadata.get("raw_data_file", "")
        raw_path = data_dir / raw_name
        condition = metadata.get("condition", "")
        capture = {
            "capture_id": metadata.get("capture_id", Path(raw_name).stem),
            "protocol_version": metadata.get("protocol_version", ""),
            "session_id": metadata.get("session_id", ""),
            "grid": metadata.get("grid", ""),
            "condition": condition,
            "phase": metadata.get("phase", "")
                     or PHASE_BY_CONDITION.get(condition, ""),
            "repeat": parse_int(metadata.get("repeat")),
            "distance_m": parse_float(metadata.get("distance_m")),
            "angle_deg": parse_float(metadata.get("angle_deg")),
            "x_m": parse_float(metadata.get("x_m")),
            "y_m": parse_float(metadata.get("y_m")),
            # Blank for Phase 1/2, where the receiver never moves from x=0.
            "receiver_x_m": parse_float(metadata.get("receiver_x_m"),
                                        default=0.0),
            "vertical_separation_m": parse_float(
                metadata.get("vertical_separation_m")),
            "capture_duration_s": parse_float(
                metadata.get("capture_duration_s")),
            "ping_interval_ms": parse_float(metadata.get("ping_interval_ms")),
            "channel": parse_int(metadata.get("channel"), default=-1),
            "bssid": metadata.get("bssid", "").lower(),
            "valid": parse_bool(metadata.get("valid")),
            "validity_notes": metadata.get("validity_notes", ""),
            "disturbance_notes": metadata.get("disturbance_notes", ""),
            "raw_data_file": raw_name,
            "raw_path": raw_path,
            "metadata": metadata,
            "packets": [],
            "load_error": "",
        }

        if not raw_path.exists():
            capture["load_error"] = "Raw data file is missing."
            captures.append(capture)
            continue

        with raw_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                try:
                    csi = json.loads(row.get("csi_json") or "[]")
                except json.JSONDecodeError:
                    csi = []
                capture["packets"].append({
                    "rssi_dbm": parse_float(row.get("rssi_dbm")),
                    "noise_floor_dbm": parse_float(row.get("noise_floor_dbm")),
                    "channel": parse_int(row.get("channel"), default=-1),
                    "source_mac": row.get("source_mac", "").lower(),
                    "first_word_invalid": parse_bool(row.get("first_word_invalid")),
                    "csi_len": parse_int(row.get("csi_len")),
                    "csi_truncated": parse_bool(row.get("csi_truncated")),
                    "dropped_packets": parse_int(row.get("dropped_packets")),
                    "csi": csi,
                })
        captures.append(capture)
    return captures


def summarise_capture(capture: dict) -> dict:
    packets = capture["packets"]
    lengths = [len(packet["csi"]) for packet in packets if packet["csi"]]
    length_counts = Counter(lengths)
    mode_length = length_counts.most_common(1)[0][0] if length_counts else 0

    usable = [
        packet for packet in packets
        if len(packet["csi"]) == mode_length and mode_length >= 2
        and not packet["csi_truncated"]
    ]
    amplitude_profile = np.array([])
    phase_profile = np.array([])
    packet_mean_amplitudes = []
    if usable:
        raw = np.asarray([packet["csi"] for packet in usable], dtype=float)
        if raw.shape[1] % 2 == 1:
            raw = raw[:, :-1]
        imaginary = raw[:, 0::2]
        real = raw[:, 1::2]
        amplitude = np.sqrt(real ** 2 + imaginary ** 2)
        phase = np.arctan2(imaginary, real)
        amplitude_profile = np.mean(amplitude, axis=0)
        # Circular mean phase per subcarrier.
        phase_profile = np.angle(np.mean(np.exp(1j * phase), axis=0))
        packet_mean_amplitudes = np.mean(amplitude, axis=1).tolist()

    rssi = [packet["rssi_dbm"] for packet in packets]
    noise = [packet["noise_floor_dbm"] for packet in packets]
    channels = Counter(packet["channel"] for packet in packets)
    source_macs = Counter(packet["source_mac"] for packet in packets if packet["source_mac"])

    # Packet yield against the nominal ping rate, when the metadata records
    # both capture duration and ping interval (protocol target ~20 pkt/s).
    expected_packets = None
    duration = capture.get("capture_duration_s")
    ping_ms = capture.get("ping_interval_ms")
    if duration and ping_ms and math.isfinite(duration) and math.isfinite(ping_ms) \
            and duration > 0 and ping_ms > 0:
        expected_packets = duration * 1000.0 / ping_ms

    summary = {
        "capture_id": capture["capture_id"],
        "protocol_version": capture.get("protocol_version", ""),
        "session_id": capture["session_id"],
        "grid": capture["grid"],
        "condition": capture["condition"],
        "phase": capture.get("phase", ""),
        "repeat": capture["repeat"],
        "distance_m": capture["distance_m"],
        "angle_deg": capture["angle_deg"],
        "x_m": capture["x_m"],
        "y_m": capture["y_m"],
        "receiver_x_m": receiver_x_m(capture),
        "vertical_separation_m": capture.get("vertical_separation_m"),
        "capture_duration_s": duration,
        "valid": capture["valid"],
        "packet_count": len(packets),
        "usable_csi_packets": len(usable),
        "usable_fraction": (len(usable) / len(packets)) if packets else None,
        "expected_packets": expected_packets,
        "packet_yield": (len(packets) / expected_packets
                         if expected_packets else None),
        "usable_packet_yield": (len(usable) / expected_packets
                                if expected_packets else None),
        "csi_length_mode": mode_length,
        "csi_length_counts": dict(sorted(length_counts.items())),
        "rssi": finite_stats(rssi),
        "noise_floor": finite_stats(noise),
        "mean_csi_amplitude": (
            float(np.mean(packet_mean_amplitudes)) if packet_mean_amplitudes else None
        ),
        "packet_amplitude_std": (
            float(np.std(packet_mean_amplitudes)) if packet_mean_amplitudes else None
        ),
        "channels": {str(k): v for k, v in sorted(channels.items())},
        "source_macs": dict(source_macs),
        "first_word_invalid_packets": sum(
            1 for packet in packets if packet["first_word_invalid"]),
        "truncated_packets": sum(1 for packet in packets if packet["csi_truncated"]),
        "dropped_packets_reported": max(
            [packet["dropped_packets"] for packet in packets], default=0),
        "load_error": capture["load_error"],
        "validity_notes": capture["validity_notes"],
        "disturbance_notes": capture["disturbance_notes"],
        "raw_data_file": capture["raw_data_file"],
        "_amplitude_profile": amplitude_profile,
        "_phase_profile": phase_profile,
    }
    summary["feature_vector"] = make_feature_vector(summary)
    return summary


def make_feature_vector(summary: dict) -> np.ndarray:
    profile = np.asarray(summary.get("_amplitude_profile", []), dtype=float)
    if profile.size == 0:
        return np.array([])
    # Exclude the first two subcarriers when the hardware flags the first
    # word invalid in most packets; otherwise keep the complete profile.
    if summary["packet_count"] and (
        summary["first_word_invalid_packets"] > summary["packet_count"] / 2
    ):
        profile = profile[2:]
    profile = profile[np.isfinite(profile)]
    if profile.size == 0 or np.mean(profile) == 0:
        return np.array([])
    normalized_profile = profile / np.mean(profile)
    rssi_mean = summary["rssi"]["mean"]
    amplitude_mean = summary["mean_csi_amplitude"]
    extra = np.array([
        (rssi_mean if rssi_mean is not None else -90.0) / 10.0,
        math.log1p(amplitude_mean or 0.0),
    ])
    return np.concatenate([normalized_profile, extra])


def validate_dataset(captures: list[dict], summaries: list[dict]) -> dict:
    issues = []
    channels = Counter()
    bssids = Counter()
    csi_lengths = Counter()

    for capture, summary in zip(captures, summaries):
        if summary["load_error"]:
            issues.append(f"{summary['capture_id']}: {summary['load_error']}")
        if summary["packet_count"] == 0:
            issues.append(f"{summary['capture_id']}: no packets loaded.")
        if summary["valid"] and summary["packet_count"] < 200:
            issues.append(
                f"{summary['capture_id']}: marked valid but has only "
                f"{summary['packet_count']} packets.")
        if len(summary["channels"]) > 1:
            issues.append(
                f"{summary['capture_id']}: multiple packet channels "
                f"{summary['channels']}.")
        if capture["channel"] >= 0 and summary["channels"]:
            observed = {int(channel) for channel in summary["channels"]}
            if observed != {capture["channel"]}:
                issues.append(
                    f"{summary['capture_id']}: metadata channel "
                    f"{capture['channel']} does not match packet channels {sorted(observed)}.")
        if capture["bssid"] and summary["source_macs"]:
            observed_macs = set(summary["source_macs"])
            if observed_macs != {capture["bssid"]}:
                issues.append(
                    f"{summary['capture_id']}: source MACs {sorted(observed_macs)} "
                    f"do not match BSSID {capture['bssid']}.")
        if summary["truncated_packets"]:
            issues.append(
                f"{summary['capture_id']}: {summary['truncated_packets']} truncated CSI packets.")
        if summary["dropped_packets_reported"]:
            issues.append(
                f"{summary['capture_id']}: firmware reported "
                f"{summary['dropped_packets_reported']} dropped packets.")
        if summary["condition"] in PHASE3_CONDITIONS:
            metadata = capture.get("metadata", {})
            if not str(metadata.get("receiver_x_m", "")).strip():
                issues.append(
                    f"{summary['capture_id']}: Phase 3 capture has no "
                    "receiver_x_m in metadata (assumed 0).")
            if not str(metadata.get("vertical_separation_m", "")).strip():
                issues.append(
                    f"{summary['capture_id']}: Phase 3 capture has no "
                    "vertical_separation_m in metadata.")
            if not any(abs(summary["x_m"] - tx_x) < 1e-6
                       for tx_x in PHASE3_TX_X_M):
                issues.append(
                    f"{summary['capture_id']}: Phase 3 transmitter x="
                    f"{summary['x_m']} m is not on the protocol line "
                    f"{list(PHASE3_TX_X_M)} m.")
            if not any(abs(summary["receiver_x_m"] - rx_x) < 1e-6
                       for rx_x in PHASE3_RECEIVER_X_M):
                issues.append(
                    f"{summary['capture_id']}: Phase 3 receiver x="
                    f"{summary['receiver_x_m']} m is not a protocol "
                    f"receiver position {list(PHASE3_RECEIVER_X_M)} m.")

        channels.update(summary["channels"])
        bssids.update(summary["source_macs"])
        if summary["csi_length_mode"]:
            csi_lengths[summary["csi_length_mode"]] += 1

    return {
        "capture_count": len(summaries),
        "valid_capture_count": sum(1 for summary in summaries if summary["valid"]),
        "invalid_capture_count": sum(1 for summary in summaries if not summary["valid"]),
        "total_packets": sum(summary["packet_count"] for summary in summaries),
        "conditions": dict(Counter(summary["condition"] for summary in summaries)),
        "phases": dict(Counter(summary.get("phase", "") for summary in summaries)),
        "receiver_x_positions_m": sorted(
            {summary["receiver_x_m"] for summary in summaries}),
        "packet_channels": dict(channels),
        "source_macs": dict(bssids),
        "csi_length_modes": {str(k): v for k, v in sorted(csi_lengths.items())},
        "issues": issues,
    }


def position_summaries(summaries: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for summary in summaries:
        groups[position_key(summary)].append(summary)

    rows = []
    for key, group in sorted(groups.items()):
        condition, distance, angle, x_m, y_m, rx_x, _vertical_key = key
        rssi_means = [item["rssi"]["mean"] for item in group
                      if item["rssi"]["mean"] is not None]
        amplitudes = [item["mean_csi_amplitude"] for item in group
                      if item["mean_csi_amplitude"] is not None]
        verticals = [item["vertical_separation_m"] for item in group
                     if item.get("vertical_separation_m") is not None
                     and math.isfinite(item["vertical_separation_m"])]
        yields = [item["packet_yield"] for item in group
                  if item.get("packet_yield") is not None]
        total_packets = sum(item["packet_count"] for item in group)
        total_usable = sum(item["usable_csi_packets"] for item in group)
        rows.append({
            "condition": condition,
            "phase": group[0].get("phase", ""),
            "distance_m": distance,
            "angle_deg": angle,
            "x_m": x_m,
            "y_m": y_m,
            "receiver_x_m": rx_x,
            "vertical_separation_m": (
                float(np.mean(verticals)) if verticals else None),
            "captures": len(group),
            "valid_captures": sum(1 for item in group if item["valid"]),
            "total_packets": total_packets,
            "total_usable_csi_packets": total_usable,
            "mean_packets_per_capture": total_packets / len(group),
            "mean_usable_packets_per_capture": total_usable / len(group),
            "usable_fraction": (
                total_usable / total_packets if total_packets else None),
            "mean_packet_yield": float(np.mean(yields)) if yields else None,
            "rssi_mean_dbm": float(np.mean(rssi_means)) if rssi_means else None,
            "rssi_repeat_std_db": float(np.std(rssi_means)) if len(rssi_means) > 1 else 0.0,
            "mean_csi_amplitude": float(np.mean(amplitudes)) if amplitudes else None,
            "amplitude_repeat_cv": (
                float(np.std(amplitudes) / np.mean(amplitudes))
                if len(amplitudes) > 1 and np.mean(amplitudes) else None
            ),
        })
    return rows


def fit_log_distance(captures: list[dict]):
    """Fit RSSI = intercept + slope * log10(distance)."""
    points = [
        (capture["distance_m"], capture["rssi"]["mean"])
        for capture in captures
        if capture["distance_m"] > 0 and capture["rssi"]["mean"] is not None
    ]
    if len({distance for distance, _ in points}) < 3:
        return None
    x = np.log10(np.asarray([point[0] for point in points], dtype=float))
    y = np.asarray([point[1] for point in points], dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    if slope >= -1.0:  # RSSI must fall meaningfully with distance.
        return None
    return {"slope": float(slope), "intercept_dbm_at_1m": float(intercept),
            "path_loss_exponent": float(-slope / 10.0), "points": len(points)}


def predict_distance(model: dict, rssi_dbm: float) -> float:
    return float(10 ** ((rssi_dbm - model["intercept_dbm_at_1m"]) / model["slope"]))


def rssi_distance_baseline(summaries: list[dict]) -> dict:
    usable = [
        summary for summary in summaries
        if summary["valid"] and summary["condition"] == "without_obstacle"
        and summary["distance_m"] > 0 and summary["rssi"]["mean"] is not None
    ]
    model = fit_log_distance(usable)
    if model is None:
        return {"available": False,
                "reason": "Need valid without-obstacle captures at at least 3 distances "
                          "with RSSI decreasing as distance increases."}

    in_sample_errors = [
        predict_distance(model, summary["rssi"]["mean"]) - summary["distance_m"]
        for summary in usable
    ]

    # Leave-one-position-out: all repeats at the test position are excluded.
    positions = sorted({position_key(summary) for summary in usable})
    cv_errors = []
    cv_rows = []
    for held_out in positions:
        train = [summary for summary in usable if position_key(summary) != held_out]
        test = [summary for summary in usable if position_key(summary) == held_out]
        fold_model = fit_log_distance(train)
        if fold_model is None:
            continue
        for summary in test:
            predicted = predict_distance(fold_model, summary["rssi"]["mean"])
            error = predicted - summary["distance_m"]
            cv_errors.append(error)
            cv_rows.append({
                "capture_id": summary["capture_id"],
                "actual_distance_m": summary["distance_m"],
                "angle_deg": summary["angle_deg"],
                "predicted_distance_m": predicted,
                "error_m": error,
            })

    return {
        "available": True,
        "model": model,
        "in_sample_distance_error_m": error_metrics(in_sample_errors),
        "leave_one_position_out_distance_error_m": error_metrics(cv_errors),
        "leave_one_position_out_rows": cv_rows,
        "note": "Preliminary RSSI-only baseline. Multipath and obstruction can "
                "make individual predictions unreliable.",
    }


def fingerprint_baseline(summaries: list[dict]) -> dict:
    """Leave-one-repeat-out nearest-centroid CSI fingerprint baseline."""
    usable = [
        summary for summary in summaries
        if summary["valid"] and summary["feature_vector"].size > 0
    ]
    if not usable:
        return {"available": False, "reason": "No valid captures with CSI features."}

    feature_lengths = Counter(summary["feature_vector"].size for summary in usable)
    common_length = feature_lengths.most_common(1)[0][0]
    usable = [summary for summary in usable
              if summary["feature_vector"].size == common_length]

    results = {}
    for condition in sorted({summary["condition"] for summary in usable}):
        condition_captures = [s for s in usable if s["condition"] == condition]
        groups = defaultdict(list)
        for summary in condition_captures:
            groups[position_key(summary)].append(summary)
        if len(groups) < 2 or not any(len(group) >= 2 for group in groups.values()):
            results[condition] = {
                "available": False,
                "reason": "Need at least 2 positions and repeated captures.",
            }
            continue

        angle_errors, distance_errors, position_errors = [], [], []
        tx_x_errors = []
        exact = 0
        rows = []
        for test in condition_captures:
            test_key = position_key(test)
            if len(groups[test_key]) < 2:
                continue
            centroids = {}
            for key, group in groups.items():
                train = [item for item in group if item is not test]
                if train:
                    centroids[key] = np.mean(
                        [item["feature_vector"] for item in train], axis=0)
            if len(centroids) < 2:
                continue
            predicted_key = min(
                centroids,
                key=lambda key: float(np.linalg.norm(
                    test["feature_vector"] - centroids[key])),
            )
            # The key includes receiver position, so a Phase 3 capture from
            # the second receiver position is a distinct fingerprint class
            # from the same transmitter position at the first receiver.
            (_, pred_distance, pred_angle, pred_x, pred_y,
             pred_receiver_x, _pred_vertical) = predicted_key
            angle_error = pred_angle - test["angle_deg"]
            distance_error = pred_distance - test["distance_m"]
            position_error = math.hypot(pred_x - test["x_m"], pred_y - test["y_m"])
            tx_x_error = pred_x - test["x_m"]
            angle_errors.append(angle_error)
            distance_errors.append(distance_error)
            position_errors.append(position_error)
            tx_x_errors.append(tx_x_error)
            exact += int(predicted_key == test_key)
            rows.append({
                "capture_id": test["capture_id"],
                "actual_distance_m": test["distance_m"],
                "actual_angle_deg": test["angle_deg"],
                "actual_x_m": test["x_m"],
                "actual_y_m": test["y_m"],
                "actual_receiver_x_m": receiver_x_m(test),
                "predicted_distance_m": pred_distance,
                "predicted_angle_deg": pred_angle,
                "predicted_x_m": pred_x,
                "predicted_y_m": pred_y,
                "predicted_receiver_x_m": pred_receiver_x,
                "angle_error_deg": angle_error,
                "distance_error_m": distance_error,
                "position_error_m": position_error,
                "tx_x_error_m": tx_x_error,
                "exact_position": predicted_key == test_key,
            })

        if not rows:
            results[condition] = {"available": False,
                                  "reason": "No testable repeated captures."}
            continue
        results[condition] = {
            "available": True,
            "tested_captures": len(rows),
            "exact_position_accuracy": exact / len(rows),
            "angle_error_deg": error_metrics(angle_errors),
            "distance_error_m": error_metrics(distance_errors),
            "position_error_m": error_metrics(position_errors),
            # For Phase 3 the transmitter moves on one X line and the
            # derived angle/distance are not meaningful; TX X error is.
            "tx_x_error_m": error_metrics(tx_x_errors),
            "rows": rows,
            "note": "Leave-one-repeat-out nearest-centroid fingerprinting. "
                    "This tests repeatability at known positions, not unseen-position "
                    "generalisation or final-antenna AoA.",
        }
    return {"available": any(value.get("available") for value in results.values()),
            "by_condition": results}


def obstacle_comparison(positions: list[dict]) -> list[dict]:
    without = {
        (row["distance_m"], row["angle_deg"], row["x_m"], row["y_m"],
         row.get("receiver_x_m", 0.0)): row
        for row in positions if row["condition"] == "without_obstacle"
    }
    rows = []
    for row in positions:
        if row["condition"] != "with_obstacle":
            continue
        key = (row["distance_m"], row["angle_deg"], row["x_m"], row["y_m"],
               row.get("receiver_x_m", 0.0))
        base = without.get(key)
        if base is None:
            continue
        rows.append({
            "distance_m": row["distance_m"],
            "angle_deg": row["angle_deg"],
            "x_m": row["x_m"],
            "y_m": row["y_m"],
            "receiver_x_m": row.get("receiver_x_m", 0.0),
            "rssi_without_dbm": base["rssi_mean_dbm"],
            "rssi_with_dbm": row["rssi_mean_dbm"],
            "rssi_delta_db": (
                row["rssi_mean_dbm"] - base["rssi_mean_dbm"]
                if row["rssi_mean_dbm"] is not None and base["rssi_mean_dbm"] is not None
                else None
            ),
            "amplitude_without": base["mean_csi_amplitude"],
            "amplitude_with": row["mean_csi_amplitude"],
            "amplitude_ratio": (
                row["mean_csi_amplitude"] / base["mean_csi_amplitude"]
                if row["mean_csi_amplitude"] and base["mean_csi_amplitude"] else None
            ),
        })
    return rows


def _comparison_row(comparison_type: str, reference: dict,
                    comparison: dict) -> dict:
    """One matched-position comparison row (Phase 3)."""
    def delta(field):
        ref, comp = reference.get(field), comparison.get(field)
        return comp - ref if ref is not None and comp is not None else None

    def ratio(field):
        ref, comp = reference.get(field), comparison.get(field)
        return comp / ref if ref and comp is not None else None

    return {
        "comparison_type": comparison_type,
        "tx_x_m": comparison["x_m"],
        "tx_y_m": comparison["y_m"],
        "vertical_separation_m": comparison.get("vertical_separation_m"),
        "reference_condition": reference["condition"],
        "comparison_condition": comparison["condition"],
        "reference_receiver_x_m": reference.get("receiver_x_m", 0.0),
        "comparison_receiver_x_m": comparison.get("receiver_x_m", 0.0),
        "reference_captures": reference["captures"],
        "comparison_captures": comparison["captures"],
        "rssi_reference_dbm": reference.get("rssi_mean_dbm"),
        "rssi_comparison_dbm": comparison.get("rssi_mean_dbm"),
        "rssi_delta_db": delta("rssi_mean_dbm"),
        "amplitude_reference": reference.get("mean_csi_amplitude"),
        "amplitude_comparison": comparison.get("mean_csi_amplitude"),
        "amplitude_ratio": ratio("mean_csi_amplitude"),
        "packets_per_capture_reference":
            reference.get("mean_packets_per_capture"),
        "packets_per_capture_comparison":
            comparison.get("mean_packets_per_capture"),
        "packet_count_ratio": ratio("mean_packets_per_capture"),
        "packet_yield_reference": reference.get("mean_packet_yield"),
        "packet_yield_comparison": comparison.get("mean_packet_yield"),
        "packet_yield_ratio": ratio("mean_packet_yield"),
        "usable_fraction_reference": reference.get("usable_fraction"),
        "usable_fraction_comparison": comparison.get("usable_fraction"),
        "usable_fraction_delta": delta("usable_fraction"),
    }


def _phase3_match_key(row: dict) -> tuple:
    # Matched geometry: same transmitter position and same vertical
    # separation. Receiver position is matched separately by the caller.
    return (
        _rounded(row.get("x_m"), 3),
        _rounded(row.get("y_m"), 3),
        _rounded(row.get("vertical_separation_m"), 3),
    )


def phase3_comparison(positions: list[dict],
                      summaries: Optional[list[dict]] = None) -> dict:
    """Phase 3 (protocol v1.3) matched comparisons.

    1. control_vs_mixed: phase3_mixed_objects vs phase3_control at the same
       transmitter X, same receiver position, same vertical separation.
       Per protocol the control line exists only at receiver x=0, so this
       isolates the mixed-object obstruction effect at that position.
    2. receiver_position: each Phase 3 condition repeated from a second
       receiver position (per protocol phase3_mixed_objects at x=+1 m)
       vs the same condition/transmitter X at the reference receiver
       position (lowest receiver X present). This is the two-position
       comparison; it does not by itself isolate obstruction at the
       second position, where there is no control line.
    """
    if summaries is not None:
        # Like the baselines, comparisons use valid captures only; the
        # position summaries passed in aggregate every capture.
        positions = position_summaries([
            summary for summary in summaries
            if summary["valid"]
            and summary["condition"] in PHASE3_CONDITIONS])
    phase3 = [row for row in positions
              if row["condition"] in PHASE3_CONDITIONS]
    if not phase3:
        return {
            "available": False,
            "reason": "No Phase 3 captures (phase3_control / "
                      "phase3_mixed_objects) in this dataset.",
            "control_vs_mixed": [],
            "receiver_position": [],
            "rows": [],
            "aggregate": {},
            "note": PHASE3_CLAIM_BOUNDARY,
        }

    control = {
        (_phase3_match_key(row), row.get("receiver_x_m", 0.0)): row
        for row in phase3 if row["condition"] == "phase3_control"
    }
    control_vs_mixed = []
    for row in sorted(
            (r for r in phase3 if r["condition"] == "phase3_mixed_objects"),
            key=lambda r: (r.get("receiver_x_m", 0.0), r["x_m"])):
        base = control.get(
            (_phase3_match_key(row), row.get("receiver_x_m", 0.0)))
        if base is not None:
            control_vs_mixed.append(
                _comparison_row("control_vs_mixed", base, row))

    receiver_position = []
    for condition in sorted({row["condition"] for row in phase3}):
        condition_rows = [r for r in phase3 if r["condition"] == condition]
        receiver_positions = sorted(
            {r.get("receiver_x_m", 0.0) for r in condition_rows})
        if len(receiver_positions) < 2:
            continue
        reference_rx = receiver_positions[0]
        reference = {
            _phase3_match_key(row): row for row in condition_rows
            if row.get("receiver_x_m", 0.0) == reference_rx
        }
        for row in sorted(
                (r for r in condition_rows
                 if r.get("receiver_x_m", 0.0) != reference_rx),
                key=lambda r: (r.get("receiver_x_m", 0.0), r["x_m"])):
            base = reference.get(_phase3_match_key(row))
            if base is not None:
                receiver_position.append(
                    _comparison_row("receiver_position", base, row))

    def aggregate(rows: list[dict]) -> dict:
        if not rows:
            return {"matched_positions": 0}
        return {
            "matched_positions": len(rows),
            "rssi_delta_db": finite_stats(
                row["rssi_delta_db"] for row in rows
                if row["rssi_delta_db"] is not None),
            "amplitude_ratio": finite_stats(
                row["amplitude_ratio"] for row in rows
                if row["amplitude_ratio"] is not None),
            "packet_count_ratio": finite_stats(
                row["packet_count_ratio"] for row in rows
                if row["packet_count_ratio"] is not None),
            "packet_yield_ratio": finite_stats(
                row["packet_yield_ratio"] for row in rows
                if row["packet_yield_ratio"] is not None),
        }

    rows = control_vs_mixed + receiver_position
    return {
        "available": bool(rows),
        "reason": ("" if rows else
                   "Phase 3 captures present but no matched control/mixed "
                   "or second-receiver-position positions yet."),
        "tx_x_positions_m": sorted({row["x_m"] for row in phase3}),
        "receiver_x_positions_m": sorted(
            {row.get("receiver_x_m", 0.0) for row in phase3}),
        "vertical_separations_m": sorted(
            {row["vertical_separation_m"] for row in phase3
             if row.get("vertical_separation_m") is not None}),
        "captures_by_condition_receiver": {
            f"{condition}@rx{rx_x:+.1f}": sum(
                row["captures"] for row in phase3
                if row["condition"] == condition
                and row.get("receiver_x_m", 0.0) == rx_x)
            for condition in sorted({r["condition"] for r in phase3})
            for rx_x in sorted({r.get("receiver_x_m", 0.0) for r in phase3})
            if any(r["condition"] == condition
                   and r.get("receiver_x_m", 0.0) == rx_x for r in phase3)
        },
        "control_vs_mixed": control_vs_mixed,
        "receiver_position": receiver_position,
        "rows": rows,
        "aggregate": {
            "control_vs_mixed": aggregate(control_vs_mixed),
            "receiver_position": aggregate(receiver_position),
        },
        "note": PHASE3_CLAIM_BOUNDARY,
    }


def public_summary(summary: dict) -> dict:
    return {
        key: value for key, value in summary.items()
        if not key.startswith("_") and key != "feature_vector"
    }


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({
                field: json.dumps(row[field]) if isinstance(row.get(field), (dict, list))
                else "" if isinstance(row.get(field), float)
                and not math.isfinite(row[field])
                else row.get(field, "")
                for field in fields
            })


def make_plots(summaries: list[dict], positions: list[dict],
               obstacle_rows: list[dict], rssi_baseline: dict,
               output_dir: Path,
               phase3: Optional[dict] = None) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []

    valid = [summary for summary in summaries if summary["valid"]]
    # Phase 3 distance_m/angle_deg are derived from the X line (|x|, +/-90
    # degrees) and are not comparable with the Phase 1/2 polar geometry;
    # Phase 3 gets its own plot below.
    valid_polar = [s for s in valid if s["condition"] not in PHASE3_CONDITIONS]
    plot_names = []

    # RSSI versus distance.
    if valid_polar:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        for condition in sorted({s["condition"] for s in valid_polar}):
            group = [s for s in valid_polar if s["condition"] == condition
                     and s["rssi"]["mean"] is not None]
            ax.scatter([s["distance_m"] for s in group],
                       [s["rssi"]["mean"] for s in group],
                       label=condition.replace("_", " "), alpha=0.8)
        if rssi_baseline.get("available"):
            model = rssi_baseline["model"]
            distances = np.linspace(
                min(s["distance_m"] for s in valid_polar),
                max(s["distance_m"] for s in valid_polar), 100)
            rssi = model["intercept_dbm_at_1m"] + model["slope"] * np.log10(distances)
            ax.plot(distances, rssi, linestyle="--", label="log-distance fit")
        ax.set_xlabel("Transmitter distance (m)")
        ax.set_ylabel("Mean RSSI (dBm)")
        ax.set_title("RSSI versus transmitter distance")
        ax.grid(True, alpha=0.3)
        ax.legend()
        fig.tight_layout()
        name = "rssi_vs_distance.png"
        fig.savefig(output_dir / name, dpi=200)
        plt.close(fig)
        plot_names.append(name)

    # RSSI versus angle.
    angles = {summary["angle_deg"] for summary in valid_polar}
    if len(angles) > 1:
        fig, ax = plt.subplots(figsize=(7, 4.5))
        for condition in sorted({s["condition"] for s in valid_polar}):
            group = [s for s in valid_polar if s["condition"] == condition
                     and s["rssi"]["mean"] is not None]
            ax.scatter([s["angle_deg"] for s in group],
                       [s["rssi"]["mean"] for s in group],
                       label=condition.replace("_", " "), alpha=0.8)
        ax.set_xlabel("Transmitter angle (degrees)")
        ax.set_ylabel("Mean RSSI (dBm)")
        ax.set_title("RSSI versus transmitter angle")
        ax.grid(True, alpha=0.3)
        ax.legend()
        fig.tight_layout()
        name = "rssi_vs_angle.png"
        fig.savefig(output_dir / name, dpi=200)
        plt.close(fig)
        plot_names.append(name)

    # CSI amplitude and phase profiles for representative captures.
    profile_captures = [
        summary for summary in valid
        if np.asarray(summary["_amplitude_profile"]).size > 0
    ]
    if profile_captures:
        selected = []
        without = [s for s in profile_captures if s["condition"] == "without_obstacle"]
        if without:
            selected.append(min(without, key=lambda s: s["distance_m"]))
            farthest = max(without, key=lambda s: s["distance_m"])
            if farthest not in selected:
                selected.append(farthest)
        with_obstacle = [s for s in profile_captures
                         if s["condition"] == "with_obstacle"]
        if with_obstacle:
            selected.append(with_obstacle[0])
        for condition in ("phase3_control", "phase3_mixed_objects"):
            group = [s for s in profile_captures
                     if s["condition"] == condition]
            if group:
                # Representative capture nearest the receiver reference.
                selected.append(min(group, key=lambda s: abs(s["x_m"])))

        fig, axes = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
        for summary in selected:
            if summary["condition"] in PHASE3_CONDITIONS:
                label = (f"{summary['condition'].replace('_', ' ')}, "
                         f"TX x={summary['x_m']:+.1f} m, "
                         f"RX x={summary['receiver_x_m']:+.1f} m")
            else:
                label = (f"{summary['condition'].replace('_', ' ')}, "
                         f"{summary['distance_m']:.0f} m, "
                         f"{summary['angle_deg']:.0f}°")
            amplitude = np.asarray(summary["_amplitude_profile"], dtype=float)
            phase = np.unwrap(np.asarray(summary["_phase_profile"], dtype=float))
            axes[0].plot(amplitude, label=label)
            axes[1].plot(phase, label=label)
        axes[0].set_ylabel("Mean CSI amplitude")
        axes[0].set_title("CSI amplitude and phase by subcarrier")
        axes[1].set_xlabel("Subcarrier index")
        axes[1].set_ylabel("Circular-mean phase (rad, unwrapped)")
        for ax in axes:
            ax.grid(True, alpha=0.3)
            ax.legend(fontsize=8)
        fig.tight_layout()
        name = "csi_amplitude_phase.png"
        fig.savefig(output_dir / name, dpi=200)
        plt.close(fig)
        plot_names.append(name)

    # Repeatability by position.
    if positions:
        labels = [
            (f"{row['condition'].replace('phase3_', 'p3 ')}\n"
             f"TX {row['x_m']:+.1f}/RX {row.get('receiver_x_m', 0.0):+.1f}m"
             if row["condition"] in PHASE3_CONDITIONS else
             f"{row['condition'].replace('_obstacle', '')}\n"
             f"{row['distance_m']:.0f}m/{row['angle_deg']:.0f}°")
            for row in positions
        ]
        fig, ax = plt.subplots(figsize=(max(7, len(positions) * 0.55), 4.5))
        ax.bar(range(len(positions)),
               [row["rssi_repeat_std_db"] or 0 for row in positions])
        ax.set_xticks(range(len(positions)), labels, rotation=45, ha="right", fontsize=7)
        ax.set_ylabel("RSSI repeat std. dev. (dB)")
        ax.set_title("Capture repeatability by position")
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        name = "repeatability.png"
        fig.savefig(output_dir / name, dpi=200)
        plt.close(fig)
        plot_names.append(name)

    # Obstacle effect.
    if obstacle_rows:
        labels = [f"{row['distance_m']:.0f}m/{row['angle_deg']:.0f}°"
                  for row in obstacle_rows]
        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.bar(range(len(obstacle_rows)),
               [row["rssi_delta_db"] or 0 for row in obstacle_rows])
        ax.axhline(0, color="black", linewidth=0.8)
        ax.set_xticks(range(len(obstacle_rows)), labels, rotation=30, ha="right")
        ax.set_ylabel("RSSI change with obstacle (dB)")
        ax.set_title("Obstacle effect at matched positions")
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        name = "obstacle_effect.png"
        fig.savefig(output_dir / name, dpi=200)
        plt.close(fig)
        plot_names.append(name)

    # Phase 3: RSSI along the transmitter X line per condition/receiver
    # position, and the matched RSSI deltas.
    phase3_positions = [row for row in positions
                        if row["condition"] in PHASE3_CONDITIONS
                        and row["rssi_mean_dbm"] is not None]
    if phase3_positions:
        fig, axes = plt.subplots(2, 1, figsize=(7, 6), sharex=True)
        series = sorted({(row["condition"], row.get("receiver_x_m", 0.0))
                         for row in phase3_positions})
        for condition, rx_x in series:
            group = sorted(
                (row for row in phase3_positions
                 if row["condition"] == condition
                 and row.get("receiver_x_m", 0.0) == rx_x),
                key=lambda row: row["x_m"])
            axes[0].plot(
                [row["x_m"] for row in group],
                [row["rssi_mean_dbm"] for row in group],
                marker="o",
                label=f"{condition.replace('_', ' ')}, RX x={rx_x:+.1f} m")
        axes[0].set_ylabel("Mean RSSI (dBm)")
        axes[0].set_title("Phase 3 RSSI versus transmitter X position")
        axes[0].grid(True, alpha=0.3)
        axes[0].legend(fontsize=8)

        delta_series = []
        if phase3:
            if phase3.get("control_vs_mixed"):
                delta_series.append((
                    "mixed - control (same RX)",
                    phase3["control_vs_mixed"]))
            if phase3.get("receiver_position"):
                delta_series.append((
                    "second RX position - reference RX",
                    phase3["receiver_position"]))
        for label, rows in delta_series:
            rows = sorted(rows, key=lambda row: row["tx_x_m"])
            axes[1].plot(
                [row["tx_x_m"] for row in rows],
                [row["rssi_delta_db"] for row in rows],
                marker="o", label=label)
        axes[1].axhline(0, color="black", linewidth=0.8)
        axes[1].set_xlabel("Transmitter X position (m)")
        axes[1].set_ylabel("Matched RSSI delta (dB)")
        axes[1].grid(True, alpha=0.3)
        if delta_series:
            axes[1].legend(fontsize=8)
        fig.tight_layout()
        name = "phase3_comparison.png"
        fig.savefig(output_dir / name, dpi=200)
        plt.close(fig)
        plot_names.append(name)

    return plot_names


def fmt(value, digits=2):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def write_report(path: Path, validation: dict, positions: list[dict],
                 rssi_baseline: dict, fingerprint: dict,
                 obstacle_rows: list[dict], plot_names: list[str],
                 phase3: Optional[dict] = None) -> None:
    lines = [
        "# ESP32-C6 CSI Analysis Report",
        "",
        "Preliminary analysis of labelled ESP32-C6 CSI captures. These results "
        "validate the acquisition and analysis pipeline; they do not validate "
        "the final metasurface antenna or through-debris localization.",
        "",
        "## Dataset",
        "",
        f"- Captures: {validation['capture_count']} "
        f"({validation['valid_capture_count']} valid, "
        f"{validation['invalid_capture_count']} invalid)",
        f"- Total packets: {validation['total_packets']}",
        f"- Conditions: {validation['conditions']}",
        f"- Phases: {validation.get('phases', {})}",
        f"- Receiver X positions (m): "
        f"{validation.get('receiver_x_positions_m', [0.0])}",
        f"- Packet channels: {validation['packet_channels']}",
        f"- CSI length modes: {validation['csi_length_modes']}",
        "",
        "## Validation issues",
        "",
    ]
    if validation["issues"]:
        lines.extend(f"- {issue}" for issue in validation["issues"])
    else:
        lines.append("- No validation issues found.")
    lines.extend([
        "",
        "## Position summary",
        "",
        "| Condition | Distance (m) | Angle (°) | TX x (m) | RX x (m) | "
        "Captures | Packets | Mean RSSI (dBm) | RSSI repeat SD (dB) | "
        "Mean CSI amplitude |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for row in positions:
        lines.append(
            f"| {row['condition']} | {fmt(row['distance_m'], 1)} | "
            f"{fmt(row['angle_deg'], 0)} | {fmt(row['x_m'], 1)} | "
            f"{fmt(row.get('receiver_x_m', 0.0), 1)} | {row['captures']} | "
            f"{row['total_packets']} | {fmt(row['rssi_mean_dbm'], 1)} | "
            f"{fmt(row['rssi_repeat_std_db'])} | "
            f"{fmt(row['mean_csi_amplitude'], 1)} |"
        )

    lines.extend(["", "## RSSI log-distance baseline", ""])
    if rssi_baseline.get("available"):
        model = rssi_baseline["model"]
        cv = rssi_baseline["leave_one_position_out_distance_error_m"]
        lines.extend([
            f"- Fitted RSSI at 1 m: {fmt(model['intercept_dbm_at_1m'], 1)} dBm",
            f"- Path-loss exponent: {fmt(model['path_loss_exponent'])}",
            f"- Leave-one-position-out distance MAE: {fmt(cv['mae'])} m",
            f"- Median absolute error: {fmt(cv['median'])} m",
            f"- p90 absolute error: {fmt(cv['p90'])} m",
            f"- Tested captures: {cv['count']}",
            "",
            rssi_baseline["note"],
        ])
    else:
        lines.append(f"Not available: {rssi_baseline.get('reason', '')}")

    lines.extend(["", "## CSI fingerprint baseline", ""])
    if fingerprint.get("available"):
        for condition, result in fingerprint["by_condition"].items():
            lines.append(f"### {condition}")
            lines.append("")
            if not result.get("available"):
                lines.append(f"Not available: {result.get('reason', '')}")
                lines.append("")
                continue
            lines.extend([
                f"- Tested captures: {result['tested_captures']}",
                f"- Exact-position accuracy: "
                f"{fmt(100 * result['exact_position_accuracy'], 1)}%",
                f"- Angle MAE: {fmt(result['angle_error_deg']['mae'], 1)}°",
                f"- Distance MAE: {fmt(result['distance_error_m']['mae'])} m",
                f"- Position MAE: {fmt(result['position_error_m']['mae'])} m",
                f"- Transmitter X MAE: "
                f"{fmt(result.get('tx_x_error_m', {}).get('mae'))} m",
                f"- Position p90 error: {fmt(result['position_error_m']['p90'])} m",
                "",
                result["note"],
                "",
            ])
    else:
        lines.append("Not available with the current dataset.")

    lines.extend(["", "## Obstacle comparison", ""])
    if obstacle_rows:
        lines.extend([
            "| Distance (m) | Angle (°) | RSSI without (dBm) | "
            "RSSI with (dBm) | Delta (dB) | Amplitude ratio |",
            "|---:|---:|---:|---:|---:|---:|",
        ])
        for row in obstacle_rows:
            lines.append(
                f"| {fmt(row['distance_m'], 1)} | {fmt(row['angle_deg'], 0)} | "
                f"{fmt(row['rssi_without_dbm'], 1)} | {fmt(row['rssi_with_dbm'], 1)} | "
                f"{fmt(row['rssi_delta_db'], 1)} | {fmt(row['amplitude_ratio'])} |"
            )
    else:
        lines.append("No matched without-/with-obstacle positions yet.")


    lines.extend(["", "## Phase 3 mixed-object comparison", ""])
    if not phase3 or (not phase3.get("rows")
                      and not phase3.get("tx_x_positions_m")):
        lines.append(
            "No Phase 3 captures (phase3_control / phase3_mixed_objects) "
            "in this dataset yet.")
    else:
        lines.extend([
            f"- Transmitter X positions (m): "
            f"{phase3.get('tx_x_positions_m', [])}",
            f"- Receiver X positions (m): "
            f"{phase3.get('receiver_x_positions_m', [])}",
            f"- Vertical separation (m): "
            f"{phase3.get('vertical_separations_m', [])}",
            f"- Captures by condition/receiver: "
            f"{phase3.get('captures_by_condition_receiver', {})}",
            "",
        ])
        for title, key, intro in (
            ("Control vs mixed objects (matched TX X, same receiver)",
             "control_vs_mixed",
             "Delta is mixed-object minus uncovered control at the same "
             "transmitter X and receiver position."),
            ("Second receiver position (matched TX X, same condition)",
             "receiver_position",
             "Delta is the shifted receiver position minus the reference "
             "receiver position for the same condition and transmitter X. "
             "Per protocol there is no control line at the shifted "
             "position, so this does not isolate the obstruction effect "
             "there."),
        ):
            lines.extend([f"### {title}", "", intro, ""])
            rows = phase3.get(key, [])
            if not rows:
                lines.extend(["No matched positions yet.", ""])
                continue
            lines.extend([
                "| TX x (m) | RX x ref → comp (m) | RSSI ref (dBm) | "
                "RSSI comp (dBm) | Delta (dB) | Amplitude ratio | "
                "Packets/capture ref → comp | Packet yield ratio |",
                "|---:|---|---:|---:|---:|---:|---|---:|",
            ])
            for row in rows:
                lines.append(
                    f"| {fmt(row['tx_x_m'], 1)} | "
                    f"{fmt(row['reference_receiver_x_m'], 1)} → "
                    f"{fmt(row['comparison_receiver_x_m'], 1)} | "
                    f"{fmt(row['rssi_reference_dbm'], 1)} | "
                    f"{fmt(row['rssi_comparison_dbm'], 1)} | "
                    f"{fmt(row['rssi_delta_db'], 1)} | "
                    f"{fmt(row['amplitude_ratio'])} | "
                    f"{fmt(row['packets_per_capture_reference'], 0)} → "
                    f"{fmt(row['packets_per_capture_comparison'], 0)} | "
                    f"{fmt(row['packet_yield_ratio'])} |"
                )
            aggregate = phase3.get("aggregate", {}).get(key, {})
            if aggregate.get("matched_positions"):
                lines.extend([
                    "",
                    f"Mean over {aggregate['matched_positions']} matched "
                    f"positions: RSSI delta "
                    f"{fmt(aggregate['rssi_delta_db']['mean'], 1)} dB, "
                    f"amplitude ratio "
                    f"{fmt(aggregate['amplitude_ratio']['mean'])}, "
                    f"packet-count ratio "
                    f"{fmt(aggregate['packet_count_ratio']['mean'])}.",
                    "",
                ])
        lines.extend([phase3.get("note", PHASE3_CLAIM_BOUNDARY), ""])

    lines.extend(["", "## Figures", ""])
    if plot_names:
        for name in plot_names:
            lines.append(f"![{name}]({name})")
            lines.append("")
    else:
        lines.append("No figures generated. Install matplotlib and rerun.")

    lines.extend([
        "## Claim boundary",
        "",
        "Use these results as preliminary indoor evidence for CSI acquisition, "
        "repeatability, direction/distance sensitivity, and obstruction effects. "
        + PHASE3_CLAIM_BOUNDARY + " "
        "Do not claim accurate 3D localization, centimetre-level accuracy, or "
        "validated through-rubble performance from this dataset.",
        "",
    ])
    path.write_text("\n".join(lines), encoding="utf-8")


def run_analysis(data_dir: Path, output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    captures = load_dataset(data_dir)
    summaries = [summarise_capture(capture) for capture in captures]
    validation = validate_dataset(captures, summaries)
    positions = position_summaries(summaries)
    rssi_baseline = rssi_distance_baseline(summaries)
    fingerprint = fingerprint_baseline(summaries)
    obstacle_rows = obstacle_comparison(positions)
    phase3 = phase3_comparison(positions, summaries)
    plot_names = make_plots(
        summaries, positions, obstacle_rows, rssi_baseline, output_dir,
        phase3=phase3)

    capture_rows = []
    for summary in summaries:
        row = public_summary(summary)
        row["rssi_mean_dbm"] = summary["rssi"]["mean"]
        row["rssi_median_dbm"] = summary["rssi"]["median"]
        row["rssi_std_db"] = summary["rssi"]["std"]
        row["noise_floor_mean_dbm"] = summary["noise_floor"]["mean"]
        capture_rows.append(row)

    write_csv(output_dir / "capture_summary.csv", capture_rows, [
        "capture_id", "protocol_version", "session_id", "grid", "condition",
        "phase", "repeat",
        "distance_m", "angle_deg", "x_m", "y_m", "receiver_x_m",
        "vertical_separation_m", "capture_duration_s",
        "valid", "packet_count",
        "usable_csi_packets", "usable_fraction", "expected_packets",
        "packet_yield", "usable_packet_yield",
        "csi_length_mode", "rssi_mean_dbm",
        "rssi_median_dbm", "rssi_std_db", "noise_floor_mean_dbm",
        "mean_csi_amplitude", "packet_amplitude_std",
        "first_word_invalid_packets", "truncated_packets",
        "dropped_packets_reported", "load_error", "validity_notes",
        "disturbance_notes", "raw_data_file",
    ])
    write_csv(output_dir / "position_summary.csv", positions, [
        "condition", "phase", "distance_m", "angle_deg", "x_m", "y_m",
        "receiver_x_m", "vertical_separation_m", "captures",
        "valid_captures", "total_packets", "total_usable_csi_packets",
        "mean_packets_per_capture", "mean_usable_packets_per_capture",
        "usable_fraction", "mean_packet_yield", "rssi_mean_dbm",
        "rssi_repeat_std_db", "mean_csi_amplitude", "amplitude_repeat_cv",
    ])
    write_csv(output_dir / "obstacle_comparison.csv", obstacle_rows, [
        "distance_m", "angle_deg", "x_m", "y_m", "receiver_x_m",
        "rssi_without_dbm",
        "rssi_with_dbm", "rssi_delta_db", "amplitude_without",
        "amplitude_with", "amplitude_ratio",
    ])
    write_csv(output_dir / "phase3_comparison.csv", phase3["rows"], [
        "comparison_type", "tx_x_m", "tx_y_m", "vertical_separation_m",
        "reference_condition", "comparison_condition",
        "reference_receiver_x_m", "comparison_receiver_x_m",
        "reference_captures", "comparison_captures",
        "rssi_reference_dbm", "rssi_comparison_dbm", "rssi_delta_db",
        "amplitude_reference", "amplitude_comparison", "amplitude_ratio",
        "packets_per_capture_reference", "packets_per_capture_comparison",
        "packet_count_ratio", "packet_yield_reference",
        "packet_yield_comparison", "packet_yield_ratio",
        "usable_fraction_reference", "usable_fraction_comparison",
        "usable_fraction_delta",
    ])

    result = {
        "validation": validation,
        "positions": positions,
        "rssi_distance_baseline": rssi_baseline,
        "csi_fingerprint_baseline": fingerprint,
        "obstacle_comparison": obstacle_rows,
        "phase3_comparison": phase3,
        "plots": plot_names,
    }
    (output_dir / "summary.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8")
    write_report(
        output_dir / "report.md", validation, positions, rssi_baseline,
        fingerprint, obstacle_rows, plot_names, phase3=phase3)
    return result


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Analyse ESP32-C6 CSI captures")
    parser.add_argument("--data-dir", default="data/raw",
                        help="Directory containing metadata.csv and raw capture CSVs")
    parser.add_argument("--output-dir", default="results",
                        help="Directory for summaries, plots, and report.md")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    result = run_analysis(Path(args.data_dir), Path(args.output_dir))
    validation = result["validation"]
    print(
        f"Analysed {validation['capture_count']} captures "
        f"({validation['valid_capture_count']} valid, "
        f"{validation['total_packets']} packets)."
    )
    print(f"Report: {Path(args.output_dir) / 'report.md'}")
    if validation["issues"]:
        print(f"Validation issues: {len(validation['issues'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

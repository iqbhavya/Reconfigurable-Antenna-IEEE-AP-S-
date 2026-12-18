# ESP32-C6 CSI Experiment Protocol

**Version:** 1.3  
**Date:** 18 December 2026  
**Project:** IEEE AP-S Reconfigurable Antenna — Team B  
**Subject:** Preliminary Wi-Fi CSI and RSSI data collection

## 1. Purpose

This protocol defines the procedure for collecting normal Wi-Fi Channel State Information (CSI) and Received Signal Strength Indicator (RSSI) data using a single ESP32-C6 receiver.

The objectives are to:

1. Record CSI and RSSI at known transmitter positions.
2. Compare measurements obtained without obstacles and with an obstruction.
3. Collect multiple packets and repeated measurements at every position.
4. Evaluate measurement repeatability.
5. Generate a labelled dataset for CSI preprocessing and preliminary direction/distance analysis.
6. Evaluate, in a project-aligned geometry, CSI/RSSI acquisition with the transmitter below a fixed mixed-object arrangement and the receiver above it, including a second known receiver position for two-position fusion analysis.

The ESP32-C6 is a preliminary measurement platform and is not part of the final antenna hardware. Results from this experiment shall not be represented as validation of the reconfigurable antenna, its D11 metasurface states (W01-W08), or final localization accuracy. Phase 3 evaluates acquisition, obstruction effect, and two-position fusion only.

## 2. Experimental Setup

### 2.1 Receiver

- One ESP32-C6-WROOM-1-N8 development board shall be used as the receiver.
- The receiver shall use its inbuilt PCB antenna.
- No external antenna or additional receiver shall be used in this experiment.
- The receiver shall remain fixed at one position throughout Phases 1 and 2. In Phase 3 it shall be placed above the transmitter line facing downward, and moved once to a second known position as specified in Section 5.3.
- Receiver orientation, height, support, and USB cable route shall remain unchanged.

### 2.2 Transmitter

- One commercial Wi-Fi transmitter shall be used, either a mobile-phone hotspot or a Wi-Fi router.
- The transmitter shall be moved between marked measurement positions.
- Transmitter orientation and height shall remain fixed at every position.
- The same transmitter shall be used for the complete dataset.

The following transmitter information shall be recorded:

- Device type and model
- SSID and BSSID/MAC address
- Operating channel
- Channel bandwidth
- Wi-Fi protocol/mode, where available
- Transmit power, where available

Wi-Fi credentials shall not be recorded in the dataset or metadata.

### 2.3 Wireless Configuration

- Operating band: 2.4 GHz
- Channel bandwidth: 20 MHz
- Operating channel: fixed throughout the dataset
- Preferred channel: channel 6, where available and suitable
- Packet generation: fixed-rate ping traffic
- Target packet rate: approximately 20 packets per second

The operating channel shall be checked before and after every session. A capture shall be marked invalid if the channel changes during acquisition.

Personnel shall not move through the direct transmitter-receiver path during capture. Doors, fans, and large movable objects shall remain in a fixed state during each session.

## 3. Coordinate System

The fixed receiver shall be located at the origin.

```text
                 +Y
                  ^
                  |
        -X        |        +X
   <--------------+-------------->
                  |
               Receiver
               at (0, 0)
```

- `+Y` is the forward direction from the receiver.
- `+X` is towards the receiver's right when viewed from above.
- `0°` means that the transmitter is directly in front of the receiver.
- Positive angles are towards the receiver's right.
- Negative angles are towards the receiver's left.

For transmitter distance `d` and angle `theta`:

```text
x = d * sin(theta)
y = d * cos(theta)
```

The receiver forward direction shall be marked and photographed. Receiver and transmitter heights should be equal where practical, with 1.0 m as the preferred height.

## 4. Measurement Positions

### 4.1 Preferred Polar Grid

Where room dimensions permit, transmitter positions shall use:

- Distances: 1, 2, 3, 4, and 5 m
- Angles: -60°, -30°, 0°, +30°, and +60°
- Total positions: 25

### 4.2 Cartesian Grid Alternative

Where the polar grid cannot fit safely, the following grid shall be used:

- `x = -2, -1, 0, +1, +2 m`
- `y = 1, 2, 3, 4, 5 m`
- Total positions: 25

Distance and angle shall be calculated from the recorded coordinates:

```text
distance = sqrt(x^2 + y^2)
angle = atan2(x, y)
```

One grid shall be selected before data collection and used consistently. Positions shall not be compressed informally because of room constraints. Any unavailable position shall be recorded as missing with the reason documented.

## 5. Data Collection Phases

Data shall be collected in the following order:

1. **Phase 1:** Measurements without obstacles
2. **Phase 2:** Measurements with an obstruction
3. **Phase 3:** Project-aligned mixed-object test with the receiver above and the transmitter below

The receiver shall not be moved during Phases 1 and 2.

### 5.1 Phase 1: Without Obstacles

- Condition: clear line of sight
- Positions: all 25 positions of the selected grid
- Repeats: 3 captures at every position
- Total captures: 75
- Settling time: 5 seconds after transmitter placement
- Nominal capture duration: 20 seconds
- Target: at least 200 valid CSI packets per capture

If the packet rate is low, capture duration may be extended to 60 seconds. Actual duration and packet count shall be recorded.

Repeat order should be varied between repeats to reduce systematic time-drift effects.

### 5.2 Phase 2: With Obstacle

After Phase 1 is complete, measurements shall be repeated with one defined obstruction between the transmitter and receiver.

One obstruction type shall be used throughout Phase 2, such as:

- Closed wooden door
- Plywood sheet
- Brick or concrete-block arrangement
- Another stable and documented obstruction

The following shall be recorded:

- Obstruction material
- Thickness
- Width and height, where applicable
- Obstruction position
- Transmitter-to-obstruction distance
- Obstruction-to-receiver distance

For the polar grid, obstruction measurements shall use:

- Distances: 2, 3, and 4 m
- Angles: -30°, 0°, and +30°
- Total positions: 9
- Repeats: 3 captures at every position
- Total captures: 27

For the Cartesian grid, obstruction measurements shall use:

- `x = -1, 0, +1 m`
- `y = 2, 3, 4 m`
- Total positions: 9
- Repeats: 3 captures at every position
- Total captures: 27

Where practical, the obstruction shall be placed approximately midway between the transmitter and receiver and perpendicular to the direct path. Actual placement shall be recorded where a fixed door or wall prevents midpoint placement.

Capture duration, settling time, and packet-count requirements shall match Phase 1.

### 5.3 Phase 3: Project-Aligned Mixed-Object Test

Phase 3 approximates the final system geometry without representing the final antenna: the receiver is mounted above, facing downward as far as practical, and the transmitter is placed below it. No XY grid shall be used.

Geometry and positions:

- Transmitter positions form a single line along X: `-1, -0.5, 0, +0.5, +1 m`, relative to the receiver reference position at `x = 0`.
- Vertical separation between receiver and transmitter shall be fixed, nominally 1.0 m, and recorded for every capture.
- Transmitter orientation shall remain fixed at every position.
- Repeats: 3 captures at every transmitter position.
- Settling time, capture duration, and packet-count requirements shall match Phase 1.

Phase 3 shall be collected in three parts, in order:

1. **Uncovered control line** (condition `phase3_control`): the five transmitter positions with no objects covering the transmitter, receiver at `x = 0`. Total: 15 captures.
2. **Mixed-object line** (condition `phase3_mixed_objects`): the same five positions with the transmitter covered by a fixed arrangement of mixed objects, receiver at `x = 0`. Total: 15 captures.
3. **Second receiver position** (condition `phase3_mixed_objects`): the mixed-object line repeated with the receiver shifted to `x = +1 m`, transmitter positions and mixed-object arrangement unchanged. Total: 15 captures.

Mixed-object arrangement requirements:

- The same objects and arrangement shall be used for all mixed-object captures. The arrangement shall not be rebuilt between captures.
- The objects used, approximate layer thickness, coverage dimensions, and coverage position relative to the transmitter shall be recorded in metadata.
- The arrangement shall be photographed from above and from the side before collection.
- Objects shall be stable and shall not rest directly on the transmitter in a way that changes its orientation or blocks ventilation/power connection.

Claim boundary: Phase 3 evaluates CSI/RSSI acquisition under a mixed-object obstruction and whether measurements from two known receiver positions improve position estimation or reduce uncertainty. A single inbuilt-antenna receiver cannot test metasurface state switching; Phase 3 results shall not be represented as validation of the D11 states W01-W08, the final antenna, or final through-debris localization accuracy.

## 6. Initial Verification Capture

Before the main dataset, three verification captures shall be recorded without obstacles:

| Capture | Polar-grid position | Cartesian-grid position | Duration |
|---|---|---|---:|
| Verification 1 | 1 m, 0° | `(0, 1) m` | 20 s |
| Verification 2 | 3 m, 0° | `(0, 3) m` | 20 s |
| Verification 3 | 5 m, 0° | `(0, 5) m` | 20 s |

The verification captures shall confirm:

- Continuous CSI packet reception
- Raw complex CSI recording
- RSSI and timestamp recording
- Correct channel and bandwidth
- Acceptable packet rate
- Correct file naming and metadata
- Successful CSI amplitude and phase plotting

Main data collection shall begin only after the verification data format is confirmed.

## 7. Capture Procedure

The following procedure shall be followed for every capture:

1. Verify the capture identifier and target transmitter position.
2. Move the transmitter to the marked position.
3. Verify distance, angle or Cartesian coordinates, height, and orientation.
4. Verify obstruction absence in Phase 1 and the Phase 3 control line, obstruction placement in Phase 2, or the unchanged mixed-object arrangement and receiver X position in Phase 3.
5. Clear personnel from the direct transmitter-receiver path.
6. Wait 5 seconds.
7. Start capture.
8. Avoid contact with the transmitter, receiver, supports, and cables during capture.
9. Prevent personnel movement through the measurement area.
10. Stop capture after the planned duration or packet target.
11. Verify packet count, channel, and file storage.
12. Record validity status and any disturbance.
13. Move the transmitter to the next position.

## 8. Metadata

Metadata shall be recorded for every capture:

- Protocol version
- Session identifier
- Capture identifier
- Date, start time, and timezone
- Grid type
- Condition: `without_obstacle`, `with_obstacle`, `phase3_control`, or `phase3_mixed_objects`
- Phase: `phase1`, `phase2`, or `phase3`, derived from the condition
- Receiver X position and vertical separation (Phase 3)
- Repeat number
- Target and actual transmitter coordinates
- Transmitter distance and angle
- Receiver height and orientation
- Transmitter height and orientation
- Transmitter type and model
- SSID and BSSID/MAC address
- Operating channel and bandwidth
- Packet-generation method and ping interval
- Capture duration
- Received and valid CSI packet counts
- Obstruction details, where applicable
- Raw-data file name
- Validity flag
- Disturbance or deviation notes

## 9. Raw Data

Raw complex CSI shall be preserved. Amplitude-only data, averaged CSI, and plots are not substitutes for raw measurements.

Where provided by the receiver firmware, every packet record shall include:

- Timestamp
- Packet sequence or index
- RSSI
- Noise floor
- Operating channel
- Channel bandwidth
- Packet type or protocol information
- CSI length
- Raw CSI real and imaginary components, or the original signed CSI byte array
- Transmitter MAC/BSSID

Packets with different CSI lengths or packet types shall retain their identifying information for separation during preprocessing.

## 10. File Naming

Polar-grid files shall use:

```text
YYYYMMDD_session01_without_obstacle_d3p0_a+30_r01.csv
YYYYMMDD_session01_with_obstacle_d3p0_a+00_r02.csv
```

Cartesian-grid files shall use:

```text
YYYYMMDD_session01_without_obstacle_x+1p0_y3p0_r01.csv
```

Phase 3 files shall include the transmitter X position and receiver X position:

```text
YYYYMMDD_session01_phase3_control_x-0p5_y+0p0_rx+0p0_r01.csv
YYYYMMDD_session01_phase3_mixed_objects_x-0p5_y+0p0_rx+1p0_r02.csv
```

File-naming rules:

1. `p` shall replace the decimal point.
2. Angle and `x` coordinate signs shall always be included.
3. Existing files shall not be overwritten.
4. Invalid captures shall be retained and flagged in metadata.
5. Replacement captures shall use distinct identifiers.

## 11. Photographic Documentation

The following photographs shall be recorded:

1. Overall measurement setup
2. Receiver orientation and forward-direction marker
3. Transmitter orientation
4. Representative transmitter position with distance measurement visible
5. Obstruction arrangement, including the Phase 3 mixed-object arrangement from above and from the side
6. Any setup deviation

Photographs shall not contain Wi-Fi credentials or unrelated private information.

## 12. Quality Control

A capture shall be marked valid only where:

- Position and metadata labels are correct.
- At least 200 valid CSI packets are recorded, unless a lower threshold is approved after verification-capture analysis.
- Operating channel remains unchanged.
- Transmitter and receiver remain stationary.
- Personnel do not cross the direct measurement path.
- Timestamps are present and monotonically increasing.
- Raw complex CSI and RSSI are recorded successfully.

A capture shall be marked invalid where:

- Position or metadata labelling is incorrect.
- Operating channel changes.
- Transmitter or receiver moves during capture.
- Personnel disturb the measurement.
- Packet count is insufficient.
- Data file is corrupted or incomplete.

Invalid captures shall be retained and flagged. Exclusion decisions shall be documented during analysis.

## 13. Data Handoff

The complete handoff shall include:

- Raw dataset
- Metadata file
- Setup photographs
- Transmitter details
- Selected grid type
- Obstruction details
- Invalid-capture and setup-deviation notes

Raw files shall not be edited before handoff. Analysis shall be performed on copies or through reproducible scripts.

Large raw datasets shall be stored separately from the source-code repository. The repository shall contain the protocol, acquisition and analysis code, metadata summaries, representative samples where appropriate, figures, and results.

## 14. Analysis

Dataset analysis shall include:

1. Verification of packet count, labels, timestamps, channel, and CSI format
2. CSI amplitude and phase plots versus subcarrier index and time
3. RSSI and CSI comparison across distance and angle
4. Direct comparison between without-obstacle and with-obstacle measurements
5. Repeatability assessment across the three repeats at every position
6. CSI preprocessing evaluation
7. Preliminary direction and distance estimation
8. Error reporting using mean absolute error, median error, and 90th-percentile error
9. Separate reporting for without-obstacle and with-obstacle conditions
10. Phase 3 comparison of uncovered control versus mixed-object coverage, and single-receiver-position versus two-receiver-position fusion
11. Documentation of invalid captures and failure cases

## 15. Limitations

1. The experiment uses one receiver with one inbuilt antenna and therefore provides one receive chain.
2. Simultaneous multi-antenna phase measurements are not available.
3. Results shall not be represented as conventional multi-antenna angle-of-arrival validation.
4. ESP32-C6 CSI scaling, phase offsets, packet format, and antenna response may differ from the final receiver.
5. Algorithms developed with this dataset require recalibration on final hardware.
6. Preliminary obstructed-path results shall not be represented as validated through-debris localization performance.
7. Phase 3 uses one inbuilt antenna and therefore cannot test D11 metasurface state switching (W01-W08) or final antenna accuracy; it evaluates acquisition, mixed-object obstruction effect, and two-position fusion only.

## 16. Revision History

| Version | Date | Description |
|---|---|---|
| 1.0 | 9 December 2026 | Initial experiment protocol |
| 1.1 | 9 December 2026 | Revised into formal technical language |
| 1.2 | 9 December 2026 | Simplified to one fixed ESP32-C6 receiver with inbuilt antenna, moved transmitter, without-obstacle measurements followed by with-obstacle measurements, and repeated captures |
| 1.3 | 18 December 2026 | Added Phase 3 project-aligned mixed-object test: receiver above facing downward, transmitter below on a single X line (no XY grid), uncovered control line, fixed mixed-object arrangement, and second receiver position shifted +1 m in X |

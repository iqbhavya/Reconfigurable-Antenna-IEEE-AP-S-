# ESP32-C6 CSI Data-Collection Software

This software implements the preliminary data-collection setup in
`docs/experiment-protocol.md` version 1.2:

- One fixed ESP32-C6 receiver using its inbuilt PCB antenna.
- One phone hotspot or router as the transmitter.
- The transmitter is moved between marked positions.
- Data is collected first without obstacles, then with one defined obstruction.
- Raw complex CSI, RSSI, packet metadata, and capture metadata are saved.

## Components

- `firmware/esp32-c6-csi-receiver/` — ESP-IDF firmware for the ESP32-C6.
- `tools/csi_logger.py` — Python host logger.
- `tools/requirements.txt` — Python dependency for serial communication.
- `tests/test_csi_logger.py` — logger tests using simulated CSI data.

## 1. Configure the transmitter

Use one phone hotspot or router throughout the session.

- Use the 2.4 GHz band.
- Fix the channel where the device allows it; channel 6 is preferred if suitable.
- Use 20 MHz bandwidth where configurable.
- Keep the transmitter model, orientation, and height fixed.
- Record the SSID and BSSID/MAC address.

The firmware requests 802.11b/g/n, HT20 bandwidth, no Wi-Fi power saving, and
legacy + HT20 CSI. It does not request HT40 or Wi-Fi 6 HE CSI, so the CSI
format remains consistent for this preliminary experiment.

## 2. Build and flash the firmware

Install ESP-IDF v5.5 or another ESP-IDF v5.x release with ESP32-C6 support.
From the repository root:

```bash
cd firmware/esp32-c6-csi-receiver
idf.py set-target esp32c6
idf.py menuconfig
```

In `menuconfig`, open **ESP32-C6 CSI Receiver** and set:

- Wi-Fi SSID
- Wi-Fi password
- Ping interval, normally `50` ms

Do not commit the generated `sdkconfig`, because it contains the Wi-Fi
password.

Build, flash, and monitor:

```bash
idf.py build
idf.py -p PORT flash monitor
```

Replace `PORT` with the board's serial port, for example `COM5` on Windows or
`/dev/ttyACM0` on Linux.

A successful connection prints a line beginning with:

```text
STATUS_JSON:{"type":"status","state":"connected",...}
```

CSI packets are then streamed as lines beginning with `CSI_JSON:`. The
firmware pings the gateway every 50 ms by default, targeting approximately
20 packets per second. The serial link runs at **921600 baud** (set in
`sdkconfig.defaults` and matching the logger default): each CSI JSON line is
roughly 0.8–1.3 KB, so the usual 115200 baud cannot carry 20 packets per
second and would silently drop packets. If the monitor shows garbled output,
check that it is also using 921600 baud. Stop the monitor before starting the
Python logger, because only one program can normally open the serial port.

## 3. Install and test the logger

From the repository root:

```bash
python -m pip install -r tools/requirements.txt
python -m unittest discover -s tests -v
```

Test the complete file-writing path without hardware:

```bash
python tools/csi_logger.py --simulate --output-dir data/test \
  --distance 3 --angle 30
```

This creates one simulated raw CSV file and `metadata.csv` in `data/test/`.

Test a simulated Phase 3 mixed-object capture:

```bash
python tools/csi_logger.py --simulate --output-dir data/test   --condition phase3_mixed_objects --x -0.5 --receiver-x 1.0   --vertical-separation 1.0
```

## 4. Collect real data

Example for polar Grid A:

```bash
python tools/csi_logger.py --port PORT --output-dir data/raw \
  --session session01 --grid polar
```

Example for Cartesian Grid B:

```bash
python tools/csi_logger.py --port PORT --output-dir data/raw \
  --session session01 --grid cartesian
```

The logger asks for session information once. For every capture it asks for:

- Condition: `without_obstacle`, `with_obstacle`, `phase3_control`, or
  `phase3_mixed_objects`
- Repeat number
- Distance and angle, or X/Y position (Phases 1 and 2)
- For Phase 3: transmitter X position on the single line, receiver X
  position, and vertical separation
- Obstruction details for obstructed captures; for
  `phase3_mixed_objects`, the mixed objects used, layer thickness,
  coverage dimensions, and coverage position
- Disturbance notes after the capture

It then waits 5 seconds for settling and captures for 20 seconds. A capture is
marked valid only when at least 200 valid packets are received and no
disturbance is reported. Invalid captures are retained and flagged in
`metadata.csv`; they are not deleted.

Useful options:

```text
--duration 20       Capture duration in seconds
--settle 5          Settling time in seconds
--channel 6         Expected fixed Wi-Fi channel
--bssid MAC         Expected transmitter BSSID/MAC
--once              Record one capture using command-line position values
--condition         without_obstacle | with_obstacle | phase3_control |
                    phase3_mixed_objects
--receiver-x        Phase 3 receiver X position in metres (default 0)
--vertical-separation
                    Phase 3 vertical separation in metres (default 1.0)
```

### Phase 3 exact steps

1. Mount the receiver above the measurement line, facing downward as far as
   practical. Fix its support and tape the USB cable so it cannot pull.
2. Mark the transmitter line on the floor: `-1, -0.5, 0, +0.5, +1 m` along
   X. No XY grid is used.
3. Set the vertical separation (nominally 1.0 m) and keep it unchanged.
4. Start the logger as above. For every Phase 3 capture select condition
   `phase3_control` or `phase3_mixed_objects`, then enter repeat number,
   transmitter X, receiver X, and vertical separation when prompted.
5. Control line first: receiver X `0`, transmitter uncovered, 3 repeats at
   each of the five X positions (15 captures).
6. Build the mixed-object arrangement over the transmitter position area.
   Photograph it from above and from the side. Do not rebuild it afterwards.
7. Mixed-object line: receiver X `0`, same five positions, 3 repeats each
   (15 captures). Enter the mixed objects, layer thickness, coverage
   dimensions, and coverage position when prompted.
8. Move only the receiver to X `+1 m`, keeping height, orientation, and the
   mixed-object arrangement unchanged. Repeat the mixed-object line
   (15 captures).
9. For every capture: place the transmitter, move clear of the path, wait
   the 5-second settling period, stay clear for the 20-second capture, check
   at least 200 valid packets, and enter disturbance notes honestly.
10. Type `q` at the condition prompt to finish. Send the complete
    `data/raw` folder and setup photos.

## 5. Output files

Each capture creates one raw CSV file, for example:

```text
20261209_session01_without_obstacle_d3p0_a+30_r01.csv
```

Each row is one received CSI packet and includes:

- Host and ESP timestamps
- RSSI and noise floor
- Channel and secondary channel
- PHY rate and baseband format
- Source and destination MAC addresses
- Packet sequence and lengths
- First-word-invalid flag
- Raw signed CSI values in `csi_json`
- Reported dropped-packet count

`metadata.csv` contains one row per capture with the position, condition,
phase (`phase1`/`phase2`/`phase3`, derived from the condition), repeat,
transmitter details, channel, packet counts, obstruction details, validity,
and disturbance notes. Phase 3 rows also record `receiver_x_m` and
`vertical_separation_m`. Phase 3 filenames include both positions, for
example:

```text
20261218_session01_phase3_mixed_objects_x-0p5_y+0p0_rx+1p0_r01.csv
```

Older `metadata.csv` files are migrated automatically to the current header
when a new capture is appended; existing rows are preserved.

## 6. Smoke test before the full dataset

Before collecting the full grid:

1. Place the transmitter 1 m in front of the receiver.
2. Record one 20-second capture.
3. Confirm that the logger reports at least 200 valid packets.
4. Repeat at 3 m and 5 m.
5. Check that channel, BSSID, CSI length, and file labels are consistent.
6. Send the three raw files, `metadata.csv`, and setup photos for verification.

Do not start the full 25-position collection until the smoke test passes.

## Limitations

- The ESP32-C6 board has one receive chain and uses its inbuilt antenna in this
  setup. It cannot validate simultaneous multi-antenna phase measurements, the
  D11 metasurface states (W01-W08), or the final metasurface antenna. Phase 3
  evaluates acquisition, mixed-object obstruction effect, and two-position
  fusion only.
- CSI amplitude and phase must be recalibrated on the final receiver and
  antenna.
- The firmware has been prepared against the ESP-IDF v5.x ESP32-C6 CSI API,
  but it still requires a build, flash, and smoke test on the physical board.

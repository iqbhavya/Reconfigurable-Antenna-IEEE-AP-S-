# IEEE AP-S Team B Roadmap and Timeline

Last updated: 10 December 2026

## Our project

We are a team of 5 taking part in the IEEE AP-S antenna competition. We have to design a receive-only reconfigurable 2x2 antenna with a transmissive metasurface.

Our idea is to detect and localize a transmitting Wi-Fi device, like a phone, below debris. The antenna will be kept above the debris and will face downward. It will scan different metasurface states, collect CSI/RSSI data, estimate the direction and distance of the device, and move to another known position only if the first estimate is not reliable.

I am Bhavya Yadav, and I am in Team B. My work is related to signal processing, state selection, and reconfigurability.

My main work is:

- Capture Wi-Fi CSI and RSSI data
- Preprocess CSI amplitude and phase
- Estimate the direction of the transmitter
- Try to estimate distance and position
- Compare the 6 metasurface states and select the best state
- Make the software interface for controlling the states
- Show direction, distance/position, and confidence on a live display
- Prepare plots, error tables, and other proof for the proposal

Our Team B deliverables have to be ready by 31 December 2026.

## How I will maintain this roadmap

- I will keep adding dated updates as we complete work.
- I will write what output or proof we got, not only what activity we did.
- I will keep completed, in-progress, planned, and blocked work separate.
- I will not mark anything complete without an output, result, file, measurement, or confirmation.
- If something changes later, I will add a correction instead of removing the old entry.

Status labels: **Done**, **In progress**, **Next**, **Planned**, **Blocked**, **To confirm**.

---

## What we have done till now

### 23 November 2026 — Team B CSI proof-of-concept plan

**Status:** Done

We prepared the Team B research and implementation plan for CSI localization under attenuation, multipath, and reflections.

In this plan, we decided:

- We will first use public CSI datasets like H-WILD, ESPARGOS-0005, ESPARGOS-0002, and FIND/WNLab.
- We will check attenuation, multipath, AoA, distance, and position separately.
- We will report angular error, distance error, and position error properly.
- We will not mix neighbouring packets randomly in train/test data because that can give misleading results.
- For our own first indoor experiment, we will start with distances of 1, 2, 3, 4, and 5 m.
- We will test directions like 0°, ±30°, and ±60° where the setup allows it.
- First we will take clear line-of-sight data, and then we will add one obstruction.
- We also wrote what proof we can claim in the proposal and what we should not claim without measurements.

Evidence: `Team_B_CSI_Datasets_Proof_of_Concept_Plan__1.pdf`

### Before 9 December 2026 — We selected 6 metasurface states

**Status:** Done in ideal-switch electromagnetic simulation; exact completion date to confirm

Right now, we have selected 6 optimal states from simulation at 2.445 GHz:

| State | Beam direction | Peak realized gain |
|---|---:|---:|
| S00 | 0° broadside | 11.37 dBi |
| S06 | -5° (-Y) | 9.78 dBi |
| S20 | +5° (+Y) | 9.78 dBi |
| S11 | +10° (+Y) | 10.63 dBi |
| S19 | -10° (-Y) | 10.64 dBi |
| S23 | +5° asymmetric | 11.08 dBi |

Our average simulated peak realized gain is 10.55 dBi, and our average total efficiency is 89.41%.

Design details we have recorded:

- Rogers RT/duroid 5880 substrate
- Relative permittivity: 2.2
- Loss tangent: 0.0009
- Substrate thickness: 0.508 mm
- Air gap above the driven patch: 13.109 mm
- Switch-link combinations for all 6 states
- Pattern-correlation matrix for all 6 states

Evidence: `results.pdf`

Important point: these are simulation results right now. We have not measured the fabricated antenna yet, so we should not present these numbers as hardware measurements.

### Before 9 December 2026 — We defined the debris-localization workflow

**Status:** Done as our proposed system workflow; exact completion date to confirm

We defined the MS03 Rev E workflow like this:

1. Keep the downward-facing antenna above the debris on a portable scanning platform.
2. First detect whether we are getting usable Wi-Fi packets from the target device.
3. Scan the 6 calibrated antenna states electronically without moving the antenna.
4. For every state, record RSSI, complex CSI, state ID, timestamp, and antenna position.
5. Estimate direction by comparing the relative responses of the different states.
6. Use RSSI for coarse distance and calibrated CSI to understand multipath and improve the estimate.
7. If the estimate is reliable, show direction, distance, position, and uncertainty.
8. If the estimate is not reliable, move the antenna to another known position, scan again, and combine the measurements. This movement will help us estimate distance through parallax.
9. If we still do not get a reliable estimate after the scan limit, report it as unresolved instead of showing a wrong location.

Evidence: `MS03_Debris_Localization_Master_Blueprint_RevE.pdf`

One thing is still to confirm: I had said our antenna can move in the x direction for some length, but the blueprint shows known XY movement. We have to finalize the movement axes and range.

### 9 December 2026 — I clarified my Team B work and deliverables

**Status:** Done

I clarified that my main work is the sensing and decision-making software for the antenna.

I have to deliver:

1. A working CSI capture system with the exact hardware and software documented.
2. A labelled dataset at known transmitter positions and distances.
3. A preprocessing script/notebook for CSI amplitude and phase.
4. A direction/AoA estimation model with estimated-versus-actual results.
5. A preliminary distance-estimation experiment with honest error reporting.
6. A Python interface to control the 6 metasurface states.
7. A simple live display showing direction, distance/position, and confidence.
8. Proposal-ready CSI plots, error tables, flowchart, and methods text.
9. A reproducible project folder with code, README, data schema, requirements, metrics, and figures.

My priority order is:

1. First prove that we can actually capture CSI.
2. Make real CSI amplitude/phase plots and a labelled dataset.
3. Show direction estimation at known angles.
4. Test distance estimation.
5. Show state control and the live display.
6. Try STFT features or a neural network only after the simple baseline works.

### 9 December 2026 — ESP32-C6 decision for preliminary data

**Status:** Decision done; ordering/receipt to confirm

Right now, just for taking data and drafting a good proposal, we are buying an ESP32-C6-WROOM-1-N8 development board with headers.

The ESP will be delivered to my friend, and he will be taking the data. He can handle the ESP32 and Python setup himself.

We will not use this ESP32-C6 in the final hardware.

We will use it only to:

- Prove that we can capture real CSI/RSSI data
- Build and test our preprocessing pipeline
- Collect a labelled indoor dataset
- Make CSI amplitude/phase plots
- Test direction, distance, fingerprinting, and Bayesian-estimation baselines
- Get preliminary results for the proposal

This data will not prove our 6 metasurface states or final antenna accuracy. When our final receiver and antenna are ready, we will have to recalibrate the algorithms using data from that hardware.

### 9 December 2026 — What we will do before getting ESP data

**Status:** Plan done; execution next

Till we get the ESP data, we will not just wait. We will prepare everything around the data:

- Freeze the experiment protocol and data schema.
- Start working with H-WILD public CSI data.
- Make the repository and software pipeline.
- Prepare the ESP32 firmware skeleton and Python host logger.
- Implement preprocessing and simple baselines.
- Make the Bayesian fusion prototype using public/synthetic data.
- Ask Team A/C for machine-readable antenna-pattern and switch-codebook data.
- Prepare the physical experiment layout and proposal skeleton.

This way, when the ESP reaches my friend, he can directly start with a short test capture instead of first figuring out the full process.

---

## Current status

### In progress

- I am maintaining this roadmap/timeline.
- We are moving from planning to implementation.

### Next

1. Build and flash the ESP32-C6 firmware on the physical board and run the 1 m, 3 m, and 5 m smoke test.
2. Confirm room size/grid, transmitter, fixed channel, and obstruction material with my friend.
3. Run the CSI analysis pipeline on the smoke-test captures as soon as they arrive.
4. Download and load H-WILD and make the first public-data CSI amplitude/phase plots.
5. Ask Team A/C for per-state antenna-pattern data and the switch codebook.

### Blocked / waiting

- ESP32-C6 ordering/receipt by my friend is not confirmed yet.
- We have not received machine-readable per-state gain/phase pattern data yet.
- Our final receiver, RF interface, antenna movement range, and state-settling time are not finalized yet.

---

## Our roadmap till 31 December 2026

### 9–10 December — Freeze definitions and project structure

**Status:** Next

- [ ] Confirm the coordinate system and angle convention.
- [ ] Confirm the first transmitter position grid.
- [ ] Freeze the CSI data schema and file-naming format.
- [ ] Freeze the metrics and train/test split rules.
- [ ] Create the repository structure and README.
- [ ] Send the dependency list to Team A/C.

Outputs we need:

- [x] Experiment protocol version 1.0
- [x] Data schema defined in the experiment protocol
- Repository skeleton
- Dependency checklist

### 10–13 December — Public-data baseline and capture software

**Status:** Planned

- [ ] Download and check the H-WILD dataset.
- [ ] Load CSI and make amplitude/phase plots.
- [ ] Implement or reproduce a baseline AoA estimation method.
- [ ] Calculate angular MAE, median error, and p90 error for different environments.
- [ ] Set up ESP-IDF on the machine used to flash the board.
- [x] Write the ESP32-C6 CSI capture firmware.
- [x] Write the Python host logger with session metadata.

Outputs we need:

- H-WILD notebook
- First CSI figures
- AoA baseline results
- Firmware/logger ready before the ESP reaches my friend

### 13–16 December — Preprocessing, baselines, and Bayesian prototype

**Status:** Planned

- [ ] Remove invalid packets and subcarriers.
- [ ] Normalize CSI amplitude.
- [ ] Sanitize/calibrate CSI phase.
- [ ] Implement windowed-convolution smoothing/filtering.
- [ ] Test STFT features if they help.
- [ ] Implement the RSSI log-distance baseline.
- [ ] Implement the CSI fingerprinting baseline.
- [ ] Implement the Bayesian position grid, posterior map, uncertainty, and report/move/unresolved decision.
- [ ] Test the full pipeline on public/synthetic data.

Outputs we need:

- Preprocessing module
- Baseline models
- Bayesian fusion prototype
- Raw-versus-processed CSI figures

### When the ESP32-C6 reaches my friend — First capture test

**Status:** Planned; date depends on delivery

- [ ] Flash the CSI firmware.
- [ ] Capture packets from a fixed phone hotspot/router.
- [ ] Check CSI, RSSI, timestamp, channel, and packet metadata.
- [ ] Save one labelled session through the Python logger.
- [ ] Plot CSI amplitude and phase.
- [ ] Repeat at three known positions and check repeatability and packet yield.

Outputs we need:

- First real ESP32-C6 CSI dataset
- Capture log/screenshot
- Amplitude/phase plots
- Packet-yield and repeatability notes

### 16–20 December — Labelled indoor dataset

**Status:** Planned; we will shift this if ESP delivery gets delayed

- [ ] Collect clear line-of-sight data at known distances and directions.
- [ ] Repeat positions in multiple sessions and different orders.
- [ ] Collect data with one obstruction.
- [ ] Record setup photos and environment details.
- [ ] Check missing packets, wrong labels, and session drift.
- [ ] Freeze the dataset version that we will use for proposal analysis.

Outputs we need:

- Labelled CSI/RSSI dataset
- Dataset summary table
- Clear-LoS versus obstruction comparison

### 20–23 December — Direction, distance, and position results

**Status:** Planned

- [ ] Check direction estimation against known positions.
- [ ] Check the RSSI-only distance baseline.
- [ ] Check the CSI-feature distance/position baseline.
- [ ] Test Bayesian fusion using repeated scans and different antenna positions.
- [ ] Make estimated-versus-actual plots.
- [ ] Make angular, range, and position error tables.
- [ ] Record failure cases and unresolved rate.

Outputs we need:

- Direction results
- Distance/position results
- Error tables
- Failure and uncertainty analysis

### 23–27 December — State interface, display, and proposal work

**Status:** Planned

- [ ] Implement the Python state-command interface for S00, S06, S20, S11, S19, and S23.
- [ ] Make a controller simulator if the final controller hardware is not ready.
- [ ] Make the live display for state, signal quality, direction, distance/position, uncertainty, and decision.
- [ ] Select the final figures for the proposal.
- [ ] Draft my Team B methods paragraph and results summary.
- [ ] Clearly separate completed preliminary results from planned final-hardware validation.

Outputs we need:

- State-control interface
- Live display/dashboard
- Proposal figures and text

### 28–30 December — Verification and claim check

**Status:** Planned

- [ ] Re-run the analysis from the raw data.
- [ ] Verify every number in our tables and proposal text.
- [ ] Check figure labels, units, coordinate conventions, and captions.
- [ ] Remove any unsupported accuracy or through-rubble claims.
- [ ] Confirm reproducibility instructions and requirements.
- [ ] Give the Team B material to the proposal owner.

Outputs we need:

- Verified results package
- Final Team B proposal contribution

### 31 December 2026 — Team B deliverables due

**Status:** Planned

We have to deliver:

- [ ] Working CSI capture system with hardware/software documented
- [ ] Labelled dataset at known positions/distances
- [ ] CSI preprocessing script/notebook
- [ ] Direction/AoA model with measured-versus-estimated results
- [ ] Preliminary distance-estimation experiment with honest error
- [ ] Python metasurface-state control interface
- [ ] Live direction/position/confidence display
- [ ] Proposal-ready figures, error table, flowchart, and methods text
- [ ] Reproducible project folder

---

## Update log

### 9 December 2026

- I created this roadmap/timeline.
- I recorded our completed planning, simulation, workflow, my Team B role, and the ESP32-C6 decision.
- I recorded that the ESP will be delivered to my friend and he will take the preliminary CSI data.
- I added our roadmap till the 31 December 2026 Team B deadline.
- I connected GitHub and pushed the first version of this roadmap to `docs/team-b-roadmap-timeline.md` on the `main` branch in commit `515b1a63a805bd65b10640f67521e6ec00859fd7`.
- I rewrote this roadmap in my own voice.
- I prepared the ESP32-C6 CSI experiment protocol, including the coordinate system, grid options, smoke test, line-of-sight and obstruction datasets, metadata, file naming, quality checks, and data handoff process. I then revised it into formal technical language, keeping it only about the experimental work. Version 1.2 simplifies the experiment to normal CSI/RSSI data from one fixed ESP32-C6 receiver with its inbuilt antenna, with the transmitter moved between positions, measurements first without obstacles and then with an obstacle, and multiple repeated captures at every position. I committed the protocol and updated roadmap to GitHub in commit `f15e84ce878265c816fc3dc54d095cc9d638ec60` with the message `docs: add ESP32 CSI experiment protocol`.
- I made a simple 3-slide PPT explaining the experiment setup, data-collection steps, and rules/checklist.
- I prepared the ESP32-C6 CSI firmware and Python host logger. The firmware connects to the transmitter hotspot/router, requests HT20 legacy/HT CSI, pings the gateway every 50 ms, and streams raw CSI/RSSI packet metadata over USB serial. The logger labels captures, saves raw packet CSV files and `metadata.csv`, and flags captures below 200 valid packets. I tested the logger with simulated CSI data; the firmware still needs to be built, flashed, and smoke-tested on the physical board.
- I committed the firmware, logger, tests, setup guide, and updated roadmap to GitHub in commit `aa8465e12c19dd79ae5ec961056452510e046519` with the message `feat: add ESP32-C6 CSI firmware and data logger`.
- I reset GitHub `main` to before both roadmap commits, back to `edd0409e6dac75a95b63a84c4891a8c28e6666b5`, and then committed this roadmap again in commit `c1e67fd65c6b701f85f44f3a24d483959080a622` with the message `docs: Team B roadmap and timeline`.

### 10 December 2026

- I built the CSI analysis pipeline for the logger CSV format. It validates captures, summarises RSSI/CSI by capture and position, checks repeatability, compares matched without-/with-obstacle positions, runs an RSSI log-distance baseline with leave-one-position-out validation, runs a CSI fingerprint baseline with leave-one-repeat-out validation, and generates proposal-ready plots plus a Markdown report. I tested it on a simulated 36-capture dataset; real smoke-test data is still pending.
- I committed the analysis pipeline, tests, guide, and updated roadmap to GitHub in commit `fbb55ddedc99f143fac5f759d1039be86b5b9aa8` with the message `feat: add CSI analysis pipeline and baselines`.
- I made a simple 4-slide PPT explaining the CSI analysis pipeline flow, validation/summaries, RSSI and fingerprint baselines, outputs, and claim boundary.
- I made a 3-page PDF with step-by-step ESP32-C6 data-collection instructions covering firmware setup, flashing, logger use, smoke test, full without-/with-obstacle collection, and data handoff.

### 18 December 2026

- I committed the CSI serial baud fix to GitHub in commit `1b9f9d729fba12c68b3ab3e5068c411443d5a0ab` with the message `fix: raise CSI serial baud to 921600 for 20 packets/sec`. It updates `sdkconfig.defaults`, the Python logger default baud, and the data-collection software guide from 115200 to 921600 so serial output can keep up with the 20 packets/second target. I also re-packaged the data-collection zip with the fix. The physical compile/flash and 1 m / 3 m / 5 m smoke test are still pending.
- I updated our ESP32 data-taking setup to match the actual project geometry. The protocol is now v1.3: Phase 1 without-obstacle and Phase 2 with-obstacle stay the same, and I added Phase 3 with the receiver above facing downward, the transmitter below on a single X line (-1 to +1 m, no XY grid), an uncovered control line, then the same line covered by a fixed mixed-object arrangement, then repeated from a second receiver position shifted +1 m in X. I updated the logger with `phase3_control` and `phase3_mixed_objects` conditions, receiver X and vertical-separation metadata, and tests; a simulated Phase 3 capture passed. This tests acquisition, mixed-object obstruction, and two-position fusion only — not the D11 metasurface states. This update is prepared locally and not committed yet.

# ROVSoftware2027 — MATE ROV 2027 (Ranger)

Software for our MATE ROV 2027 Ranger tasks. This repo was previously based on
[EasternEdgeRobotics/Software_2026](https://github.com/EasternEdgeRobotics/Software_2026);
the Eastern Edge code has been removed and we run **BlueOS + Cockpit** instead.

## ✅ Software Task Checklist

- [x] **1.2 Video image processing** — ✅ done
- [ ] **2.3 Data processing: hurricane** — Jovan — code vendored in `tasks/task-2.3-hurricane/`, bench-test pending
- [ ] **2.4 Autonomous docking** — Alvin — not started
- [x] **2.6 Auto return to surface** — ✅ done (BlueOS + Cockpit setup)

---

## Task 1.2 — Video Image Processing (✅ done)

**Status:** capture + fisheye-correction pipeline done; species identification not implemented.
**Owner:** science officer team.

**What it is.** MATE 1.2 asks for a program that autonomously identifies species along a
mid-water transect (5 pts), and identifies species up to 20 (up to 20 pts). What exists here
is the front half of that pipeline: a frame source that pulls frames from an RTSP stream or a
USB camera, with either an FFmpeg subprocess backend or an OpenCV `VideoCapture` backend, and
fisheye/pinhole correction helpers that turn those frames into undistorted images. The
classifier that names species is not written yet.

**Code location.**
- `science_officer/shared/frame_capture.py` — `create_frame_source()`, `FrameSourceConfig`, FFmpeg and OpenCV backends.
- `science_officer/shared/fisheye_list.py` — per-source correction lookup (`get_correction()`).
- `science_officer/shared/opencv_helpers.py` — `prepare_fisheye()`, `prepare_pinhole()`, on-screen helpers.
- `science_officer/shared/common_args.py` — shared `--source-type/--source/--resolution/--capture-backend/--fisheye-*` flags.
- `Tools/cv2_fisheye_calibration.py` — checkerboard calibration tool that prints `FISHEYE_K`/`FISHEYE_D` or `PINHOLE_K`/`PINHOLE_D` matrices for the helpers above.

**How to run.** Calibrate a USB camera from the repo root (accepts `--checker-board-width`,
`--checker-board-height`, `--checker-size`, `--samples`, `--show-undistorted`,
`--calibration-set-dir`, `--load-calibration-set`, `--no-save-calibration-set`):

```bash
cd /Users/ryanyeung/ROVSoftware2027
python3 Tools/cv2_fisheye_calibration.py --source-type usb --source usb0
```

Over the tether instead (`--source-type video` is the default; the FFmpeg backend needs an
explicit resolution):

```bash
python3 Tools/cv2_fisheye_calibration.py \
  --source-type video \
  --source rtsp://192.168.137.200:8554/cam \
  --capture-backend ffmpeg \
  --resolution 1280x720
```

See [`science_officer/README.md`](science_officer/README.md) for the shared-library notes.

---

## Task 2.3 — Data Processing: Hurricane (Jovan)

> **Built by Jovan** — [JovanCodes0103/rov-hurricane-tracker](https://github.com/JovanCodes0103/rov-hurricane-tracker).
> Copied into this repo 2026-12-14, all credit to him.

**Status:** code vendored, bench-test pending.
**Owner:** Jovan.

**What it is.** An offline, single-file hurricane tracker for MATE 2.3 "Video Review: AI
Predictions From Satellite Imagery". It reads the hurricane eye's latitude/longitude off a
printed map grid by calibrating on the graticule lines and clicking the eye, plots a track from
an 8-point CSV (time, speed, Saffir-Simpson category), and predicts the next four positions with
an MLP trained on NOAA IBTrACS best-track data — trained weights are embedded in the file, so
it runs with nothing but `python3`, no internet and no installs.

**Code location.** `tasks/task-2.3-hurricane/` — `hurricane_tracker.py` is the deliverable;
`train.py`, `evaluate.py`, `nasa_data.py`, `make_sample_map.py` are dev tools;
`sample_track.csv` is a sample track import.

**How to run.**

```bash
cd tasks/task-2.3-hurricane
python3 hurricane_tracker.py
```

The app serves itself on `http://127.0.0.1:<port>/` (optional port argument:
`python3 hurricane_tracker.py 8000`). Self-test: append `?selftest` to the URL and expect
`SELFTEST OK 27`.

![Practice hurricane map — eye at 18°28'N 153°11'W](tasks/task-2.3-hurricane/sample_map_18-28N_153-11W.png)

![Example plotted hurricane track chart](tasks/task-2.3-hurricane/figure311.png)

Full competition-day workflow, the blind-forecast evaluation numbers (F1–F4 errors,
persistence comparison) and known weak spots live in
[`tasks/task-2.3-hurricane/README.md`](tasks/task-2.3-hurricane/README.md) — that file is
authoritative.

---

## Task 2.4 — Autonomous Docking (Alvin)

**Status:** not started.
**Owner:** Alvin.

**What it is.** MATE 2.4 "Catch the Pass: Cargo Payload Docking" — the ROV starts at the
surface, and after the pilot presses start it must maneuver a cargo payload (a 5-gallon bucket
carrying a 2-inch PVC pipe with an AprilTag on the end) into the docking bay port (4-inch PVC,
with an upward-facing camera inside) completely hands-free. The AprilTag and the upward camera
are the sensing path; the run is scored on the docking being autonomous rather than flown.

```mermaid
flowchart LR
  A[ROV at surface] --> B[Pilot presses start]
  B --> C[Upward camera in docking port]
  C --> D[AprilTag on 2-inch PVC end]
  D --> E[Approach + align]
  E --> F[Payload inserted into 4-inch port]
```

**Code location.** None yet — it will land in `tasks/task-2.4-docking/`.

---

## Task 2.6 — Auto Return to Surface (✅ done)

**Status:** ✅ done (BlueOS + Cockpit setup).
**Owner:** software team.

**What it is.** MATE 2.6 "Technical Difficulties" is a loss-of-comms task. Pre-competition, the
team presents a loss-of-comms protocol to the judges (5 pts). In the water, after comms are
disengaged the ROV must surface: fully autonomously (20 pts), by the pilot initiating an onboard
program (10 pts), or by buoyancy (5 pts) — and must signal the mission station (5 pts).

Our setup is a Raspberry Pi running **BlueOS** with a Pixhawk on ArduSub, operated topside from
**BlueOS Cockpit in a browser** rather than QGroundControl. The ROS-side support is
`ardusub_bridge`, which streams `MANUAL_CONTROL` at 20 Hz to the Pixhawk and holds a
pilot-loss failsafe: if `/pilot_input` stops arriving for `pilot_timeout_ms` (default 1000 ms)
it sends neutral `MANUAL_CONTROL` with heave `z = 500` instead of the last command.

```mermaid
flowchart TD
  A[Cockpit in browser — topside] -->|ROS 2 over tether| B[BlueOS on Raspberry Pi]
  B -->|MAVLink UDP 14550 or USB /dev/ttyACM0| C[Pixhawk — ArduSub]
  C -->|MAIN OUT 1-8| D[Thrusters]
```

**Code location.** `ros_workspace/src/ardusub_bridge/` (`mavlink_bridge_node.py`,
`ardusub_protocol.py`), interfaces in `ros_workspace/src/rov_interfaces/`
(`PilotInput`, `VehicleTelemetry`, `VehicleCommand`).

**How to run the bridge tests** (no ROS 2 install needed, uses `uv`):

```bash
cd ros_workspace/src/ardusub_bridge
PYTHONPATH=. uv run --with pytest --with pymavlink pytest -v test/
```

Setup guide: [`docs/ARDUSUB_OPTION_B.md`](docs/ARDUSUB_OPTION_B.md).

---

## Repository structure

| Path | What's in it |
| :--- | :--- |
| [`ros_workspace/`](ros_workspace/) | ROS 2 Jazzy workspace — `ardusub_bridge` (MAVLink bridge) and `rov_interfaces` (`PilotInput`, `VehicleTelemetry`, `VehicleCommand`). |
| [`science_officer/`](science_officer/) | Task 1.2 Python video pipeline: `shared/` capture + fisheye-correction libs, `README.md` for usage. |
| [`Tools/`](Tools/) | Standalone utilities — `cv2_fisheye_calibration.py` (checkerboard calibration). |
| [`tasks/`](tasks/) | Per-task competition code — `task-2.3-hurricane/` (Jovan's tracker). |
| [`docs/`](docs/) | [BlueOS + Cockpit setup guide](docs/ARDUSUB_OPTION_B.md) for Task 2.6. |

---

## Credits

- **Jovan** — [JovanCodes0103/rov-hurricane-tracker](https://github.com/JovanCodes0103/rov-hurricane-tracker),
  author of Task 2.3. Code vendored here with full credit to him.
- **[EasternEdgeRobotics/Software_2026](https://github.com/EasternEdgeRobotics/Software_2026)** (MIT) —
  this repo was originally imported from it. Their BlueStar runtime code has been removed by our
  decision; the LICENSE is retained for the trimmed generic interface and video-pipeline code
  that originated there.

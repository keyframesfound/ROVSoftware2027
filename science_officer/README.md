# Task 1.2 — Video Image Processing

Generic video capture and image-processing code shared by this year's
science-officer task programs. It contains no task-specific logic.

All modules live in `science_officer/shared/` and are imported as
`science_officer.shared.<module>` from the repo root, or `shared.<module>` when
running from inside `science_officer/`.

## What `shared/` provides

| Module | Purpose |
| --- | --- |
| `frame_capture.py` | Frame sources over two backends. `FFmpegFrameSource` (ffmpeg subprocess, RTSP-friendly) and `OpenCVFrameSource` (USB / `cv2.VideoCapture`). `FrameSourceConfig.from_args(args)` + `create_frame_source(config)` build the right source from CLI args; both expose `start()` / `read()` / `release()`. |
| `fisheye_list.py` | `get_correction(source, width, height)` — saved fisheye/pinhole camera matrices (`K`, `D`) for known sources, with a generic fallback for other cameras. |
| `opencv_helpers.py` | Drawing and undistortion helpers: `text_with_background()`, `draw_zoom_cursor()`, `prepare_fisheye()`, `prepare_pinhole()`. |
| `common_args.py` | Shared argparse builders: `video_args()` (`--source-type`, `--source`, `--resolution`, `--capture-backend`, `--ffmpeg-loglevel`), `fisheye_args()` (`--fisheye-correction`, `--fisheye-type`), `measurement_args()`. |

This is a library, not a set of runnable tools: a task program builds its own
entry point, calls the `common_args` builders, and then uses `frame_capture` to
read frames and `opencv_helpers` / `fisheye_list` to process them.

## Fisheye calibration

`Tools/cv2_fisheye_calibration.py` is the runnable tool built on this pipeline.
It captures checkerboard samples from a live source and prints calibration
matrices for both the pinhole and fisheye models (copy the output into
`shared/fisheye_list.py`).

```sh
python3 Tools/cv2_fisheye_calibration.py --source-type video \
    --source rtsp://192.168.137.200:8554/cam \
    --resolution 1280x720 --capture-backend ffmpeg
```

Flags (see `--help`): `--checker-board-width` (default 11 inner corners),
`--checker-board-height` (default 8), `--checker-size` (default 20.0 mm),
`--samples` (default 25), `--show-undistorted`, `--calibration-set-dir`,
`--load-calibration-set`, `--no-save-calibration-set`, plus the
`common_args.video_args` flags above.

## Status

Done. Verified with `python3 -m py_compile` and module imports (requires
`opencv-python` and `numpy`).

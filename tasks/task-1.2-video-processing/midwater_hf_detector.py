import os
import argparse
from dataclasses import dataclass, field
from typing import Dict, List

import cv2
import torch
import pandas as pd
from tqdm import tqdm
from huggingface_hub import hf_hub_download, list_repo_files
from ultralytics import YOLO

MODELS = {
    "megalodon": "FathomNet/megalodon-2024-yolov11",
    "midwater": "FathomNet/2025-MBARI-Midwater-Supercategory-Object-Detector",
}


@dataclass
class OrganismTrack:
    track_id: int
    first_frame: int
    last_frame: int
    confs: List[float] = field(default_factory=list)
    labels: List[str] = field(default_factory=list)

    def update(self, frame_idx: int, conf: float, label: str):
        self.last_frame = frame_idx
        self.confs.append(conf)
        self.labels.append(label)

    @property
    def peak_conf(self) -> float:
        return max(self.confs) if self.confs else 0.0

    @property
    def top_label(self) -> str:
        return max(set(self.labels), key=self.labels.count) if self.labels else "organism"


def get_device() -> str:
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def load_weights(model_key: str, weights_path: str = None, cache_dir: str = "./models") -> str:
    if weights_path and os.path.exists(weights_path):
        return weights_path
    local_dir = os.path.join(cache_dir, model_key)
    if os.path.isdir(local_dir):
        for fname in os.listdir(local_dir):
            if fname.endswith(".pt"):
                return os.path.join(local_dir, fname)
    os.makedirs(local_dir, exist_ok=True)
    repo_id = MODELS[model_key]
    pt_files = [f for f in list_repo_files(repo_id) if f.endswith(".pt")]
    return hf_hub_download(repo_id=repo_id, filename=pt_files[0], local_dir=local_dir)


def process_video(video_path: str, weights_file: str, output_dir: str = "./output",
                  imgsz: int = 640, stride: int = 5, possible_conf: float = 0.20,
                  definitive_conf: float = 0.45, min_duration_s: float = 0.5,
                  show_preview: bool = False):
    device = get_device()
    model = YOLO(weights_file)

    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    os.makedirs(output_dir, exist_ok=True)
    base_name = os.path.splitext(os.path.basename(video_path))[0]
    out_video = os.path.join(output_dir, f"{base_name}_hf_annotated.mp4")
    out_xlsx = os.path.join(output_dir, f"{base_name}_hf_species_log.xlsx")
    out_csv = os.path.join(output_dir, f"{base_name}_hf_species_log.csv")

    writer = cv2.VideoWriter(out_video, cv2.VideoWriter_fourcc(*"mp4v"), fps, (orig_w, orig_h))

    tracks: Dict[int, OrganismTrack] = {}
    last_boxes = []

    pbar = tqdm(total=total_frames, desc=f"{device.upper()} | stride={stride}", unit="fr")
    frame_idx = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if frame_idx % stride == 0:
            results = model.track(
                frame,
                persist=True,
                tracker="bytetrack.yaml",
                conf=possible_conf,
                iou=0.5,
                imgsz=imgsz,
                device=device,
                verbose=False,
            )
            last_boxes = []
            res = results[0]
            if res.boxes is not None and len(res.boxes) > 0:
                boxes_xyxy = res.boxes.xyxy.cpu().numpy()
                confs = res.boxes.conf.cpu().numpy()
                clss = res.boxes.cls.cpu().numpy().astype(int)
                ids = res.boxes.id.cpu().numpy().astype(int) if res.boxes.id is not None else [-1] * len(boxes_xyxy)

                for box, conf, cls_id, tid in zip(boxes_xyxy, confs, clss, ids):
                    cls_name = model.names.get(cls_id, "organism")
                    if tid != -1:
                        if tid not in tracks:
                            tracks[tid] = OrganismTrack(tid, frame_idx, frame_idx)
                        tracks[tid].update(frame_idx, float(conf), cls_name)
                    last_boxes.append((tuple(map(int, box)), float(conf), cls_name, int(tid)))

        for (x1, y1, x2, y2), conf, cls_name, tid in last_boxes:
            is_def = conf >= definitive_conf
            color = (0, 220, 0) if is_def else (0, 200, 255)
            status = "Definitive" if is_def else "Possible"
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, f"ID {tid} | {cls_name} ({conf:.2f}) [{status}]",
                        (x1, max(22, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA)

        cv2.putText(frame, f"Time: {frame_idx / fps:05.1f}s", (15, 35),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
        writer.write(frame)

        if show_preview:
            cv2.imshow("MATE 2027 Detector (Q to stop)", cv2.resize(frame, (960, int(orig_h * (960 / orig_w)))))
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

        frame_idx += 1
        pbar.update(1)

    pbar.close()
    cap.release()
    writer.release()
    cv2.destroyAllWindows()

    valid_tracks = sorted(
        [t for t in tracks.values() if ((t.last_frame - t.first_frame + 1) / fps) >= min_duration_s],
        key=lambda t: t.first_frame,
    )

    rows = []
    for idx, t in enumerate(valid_tracks, start=1):
        is_def = t.peak_conf >= definitive_conf
        window_str = f"Appears from {round(t.first_frame / fps)}s to {round(t.last_frame / fps)}s"
        rows.append({
            "Species #": f"Species #{idx}",
            "Detected Class": t.top_label,
            "Definitive Species of Interest": window_str if is_def else "",
            "Possible Species of Interest": "" if is_def else window_str,
            "Start (s)": round(t.first_frame / fps, 1),
            "End (s)": round(t.last_frame / fps, 1),
            "Duration (s)": round((t.last_frame - t.first_frame) / fps, 1),
            "Peak Confidence": round(t.peak_conf, 2),
        })

    df = pd.DataFrame(rows)
    df.to_csv(out_csv, index=False)
    df.to_excel(out_xlsx, index=False, sheet_name="Midwater Detections")
    print(f"\n[DONE] Logged {len(valid_tracks)} organisms -> {out_xlsx}")
    print(f"       Video -> {out_video}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--video", required=True)
    p.add_argument("--model", choices=["megalodon", "midwater"], default="megalodon")
    p.add_argument("--weights", default=None)
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--stride", type=int, default=5)
    p.add_argument("--possible-conf", type=float, default=0.20)
    p.add_argument("--definitive-conf", type=float, default=0.45)
    p.add_argument("--preview", action="store_true")
    args = p.parse_args()

    w = load_weights(args.model, args.weights)
    process_video(args.video, w, imgsz=args.imgsz, stride=args.stride,
                  possible_conf=args.possible_conf, definitive_conf=args.definitive_conf,
                  show_preview=args.preview)

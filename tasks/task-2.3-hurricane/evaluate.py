#!/usr/bin/env python3
"""Evaluate the embedded path model on real hurricane tracks: hide the last 5
points, feed the first 8, predict 4, compare against the erased truth.

Also writes competition-style practice CSVs (Time, Lat DMS, Lon DMS, Wind, Pressure)
for tab 2/3, like the data sheet the judges hand out.

Run: python3 evaluate.py [storm-list]   (dev-only; reads data/, needs numpy)
"""
import csv
import json
import math
import os
import random
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import train  # reuse load_storms + feature layout

APP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hurricane_tracker.py")
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval_data")
HIST, FUT = 8, 4

NAUT_M = 1852.0


def load_model():
    src = open(APP_FILE, encoding="utf-8").read()
    blob = re.search(r"/\*MODEL_JSON_START\*/(.*?)/\*MODEL_JSON_END\*/", src, re.S).group(1)
    M = json.loads(blob)
    assert len(M["W1"]) == M["hidden"] * M["n_in"] and len(M["W2"]) == len(M["osd"]) * M["hidden"]
    assert all(np.isfinite(M[k]).all() for k in ("mu", "sd", "W1", "b1", "W2", "b2")) and min(M["sd"]) > 0
    return {
        "W1": np.array(M["W1"]).reshape(M["hidden"], M["n_in"]).T,  # (n_in, hidden) for x @ W1
        "b1": np.array(M["b1"]),
        "W2": np.array(M["W2"]).reshape(len(M["osd"]), M["hidden"]).T,  # (hidden, 8) for h @ W2
        "b2": np.array(M["b2"]),
        "mu": np.array(M["mu"]), "sd": np.array(M["sd"]),
        "omu": np.array(M["omu"]), "osd": np.array(M["osd"]),
    }


def predict(model, rows):
    f = []
    for k in range(1, len(rows)):
        a, b = rows[k - 1], rows[k]
        f += [b[0] - a[0], b[1] - a[1], b[2] - a[2], b[3] - a[3], 0.0]
    lat, lon, wind, pres = rows[-1][:4]
    dLat = sum(r[0] for r in rows[1:]) - sum(r[0] for r in rows[:-1])
    dLat /= len(rows) - 1
    dLon = sum(r[1] for r in rows[1:]) - sum(r[1] for r in rows[:-1])
    dLon /= len(rows) - 1
    sp = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(rows, rows[1:])) / (len(rows) - 1)
    f += [lat, lon, wind, pres, 28.0, sp, math.atan2(dLon, dLat)]
    x = (np.array(f) - model["mu"]) / model["sd"]
    h = np.tanh(x @ model["W1"] + model["b1"])
    out = (h @ model["W2"] + model["b2"]) * model["osd"] + model["omu"]
    pts = []
    la, lo = rows[-1][0], rows[-1][1]
    for k in range(FUT):
        la += out[2 * k]
        lo += out[2 * k + 1]
        pts.append((la, lo))
    return pts


def nm(a, b):
    return math.hypot((a[0] - b[0]) * 60, (a[1] - b[1]) * 60 * math.cos(math.radians((a[0] + b[0]) / 2)))


def dms_hms(hemi, v):
    a = abs(v)
    d = int(a)
    m = int((a - d) * 60)
    s = round(((a - d) * 60 - m) * 60)
    if s == 60:
        m += 1
        s = 0
    if m == 60:
        m = 0
        d += 1
    return f"{d}°{m:02d}'{s:02d}\" {hemi}"


from datetime import datetime, timezone


def fmt_time(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")


def write_csv(path, seg, times):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Time", "Latitude", "Longitude", "Wind Speed", "Pressure"])
        for row, t in zip(seg, times):
            w.writerow([fmt_time(t), dms_hms("N", row[0]), dms_hms("W", row[1]),
                        f"{round(row[2])} km/h", f"{round(row[3])} mb"])


def _norm_name(n):
    # IBTrACS says NOT_NAMED, HF says UNNAMED: one token, or unnamed storms leak into "unseen"
    n = n.strip().upper()
    return "UNNAMED" if n in ("NOT_NAMED", "UNNAMED") else n


def ibtracs_names():
    """(NAME.upper(), str(YEAR)) for every named storm in the on-disk IBTrACS
    copy. HF storm SIDs (AL022024) can't be matched to IBTrACS v04r00 SIDs
    (1851175N26270 — different scheme), so the blind-test dedup uses names."""
    names = set()
    for name in train.IN_FILES:
        p = os.path.join(train.DATA_DIR, name)
        if not os.path.exists(p):
            continue
        with open(p, newline="", encoding="utf-8", errors="replace") as f:
            rd = csv.reader(f)
            hdr = [h.upper() for h in next(rd)]
            try:
                iN, iS = hdr.index("NAME"), hdr.index("SEASON")
            except ValueError:
                continue
            for row in rd:
                if row and len(row) > max(iN, iS) and row[iN].strip():
                    names.add((_norm_name(row[iN]), row[iS].strip()))
    return names


def hf_blind(model, n=8):
    """Blind-test on HuggingFace hurricanes.csv storms NOT in IBTrACS training,
    matched by (name, year): HF storm_name/storm_year vs IBTrACS NAME/SEASON."""
    ffile = os.path.join(train.DATA_DIR, "hf_hurricanes.csv")
    if not os.path.exists(ffile):
        sys.exit("hf_hurricanes.csv missing in data/ — download from "
                 "https://huggingface.co/datasets/EduDevCommons/hurricane-database (hurricanes.csv)")

    known = ibtracs_names()
    raw = []
    for sid, a, t in train.parse_hf(ffile):
        if len(a) >= HIST + FUT + 1:
            raw.append((sid, a, t))
    # pull the name/year for each HF sid from the CSV rows (parse_hf drops them)
    by_sid = {}
    with open(ffile, newline="", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            key = (_norm_name(r["storm_name"]), r["storm_year"].strip())
            if r["storm_id"].strip() not in by_sid and r["storm_name"].strip():
                by_sid[r["storm_id"].strip()] = key
    unseen = [(sid, a, t) for sid, a, t in raw
              if sid in by_sid and by_sid[sid] not in known]
    print(f"HF storms >= {HIST+FUT+1} pts: {len(raw)}; "
          f"named ones not in IBTrACS training: {len(unseen)}")
    rng = random.Random(11)
    rng.shuffle(unseen)
    os.makedirs(OUT_DIR, exist_ok=True)

    tot_err, tot_pers = [], []
    picked = 0
    for sid, arr, ts in unseen:
        if picked >= n:
            break
        # training is strict 3 h: only uniform-cadence windows are a fair test
        cand = []
        for i in range(HIST - 1, len(arr) - FUT):
            gaps = np.diff(ts[i - HIST + 1 : i + FUT + 1]) / 3600.0
            if np.abs(gaps - gaps[0]).max() < 1e-6:
                cand.append(i)
        if not cand:
            continue
        picked += 1
        i = cand[rng.randrange(len(cand))]
        g = (ts[i] - ts[i - 1]) / 3600.0  # native cadence, hours
        seg = arr[i - HIST + 1 : i + 1 + FUT]
        tseg = ts[i - HIST + 1 : i + 1 + FUT]
        first, truth = list(seg[:HIST]), list(seg[HIST:])
        # model deltas are per 3 h: rescale to the native gap (persistence already native)
        fc, la, lo, pla, plo = [], first[-1][0], first[-1][1], first[-1][0], first[-1][1]
        for p in predict(model, first):
            la += (p[0] - pla) * g / 3.0
            lo += (p[1] - plo) * g / 3.0
            fc.append((la, lo))
            pla, plo = p
        dLa, dLo = first[-1][0] - first[-2][0], first[-1][1] - first[-2][1]
        errs = [nm(p, t) for p, t in zip(fc, truth)]
        pers = []
        la, lo = first[-1][:2]
        for t in truth:
            la, lo = la + dLa, lo + dLo
            pers.append(nm((la, lo), t[:2]))
        tot_err += errs
        tot_pers += pers
        print(f"\n=== HF {sid} (native {g:g} h steps, window @ {arr[i-1,0]:.2f}N {arr[i-1,1]:.2f}E) ===")
        print(f"{'step':<5}{'truth lat':<11}{'fc lat':<11}{'err nm':<8}{'truth lon':<11}{'fc lon':<11}")
        for k, t in enumerate(truth):
            print(f"F{k+1:<4}{t[0]:<11.3f}{fc[k][0]:<11.3f}{errs[k]:<8.1f}{t[1]:<11.3f}{fc[k][1]:<11.3f}")
        write_csv(os.path.join(OUT_DIR, f"test_storm_hf_{sid}.csv"), first, tseg[:HIST])

    e, p = np.array(tot_err), np.array(tot_pers)
    print(f"\nHF-unseen  MEAN forecast error per step: {e.mean():.1f} nm ({e.mean()/60:.2f} deg)  max {e.max():.1f}")
    print(f"HF-unseen  persistence MEAN error per step: {p.mean():.1f} nm ({p.mean()/60:.3f} deg)")
    print(f"\nPractice CSVs written to {OUT_DIR}/test_storm_hf_*.csv (load into tab 2; run tab 3 model)")


def blind_errors(model, seed=7, n=8):
    """Hide-last-5 blind test on n real IBTrACS windows (the evaluate.py protocol).
    Returns (errs, pers, wins): errs/pers are (n, FUT) nm arrays on the SAME
    windows (model and persistence must be compared on identical storms), wins
    holds the per-window detail for printing. Also used as train.py's embed gate."""
    storms = []
    for name in train.IN_FILES:
        for arr, ts in train.load_storms(os.path.join(train.DATA_DIR, name)):
            if len(arr) >= HIST + FUT + 1:
                storms.append((name, arr, ts))
    rng = random.Random(seed)
    rng.shuffle(storms)
    errs, pers, wins = [], [], []
    for idx, (file, arr, ts) in enumerate(storms[:n]):
        i = rng.randint(HIST - 1, len(arr) - FUT - 1)  # window covers i-HIST+1 .. i+FUT
        seg = arr[i - HIST + 1 : i + 1 + FUT]  # 8+5 rows
        tseg = ts[i - HIST + 1 : i + 1 + FUT]
        first, truth = list(seg[:HIST]), list(seg[HIST:])
        fc = predict(model, first)
        errs.append([nm(p, t) for p, t in zip(fc, truth)])
        dLa, dLo = first[-1][0] - first[-2][0], first[-1][1] - first[-2][1]
        la, lo = first[-1][:2]
        pp = []
        for t in truth:
            la, lo = la + dLa, lo + dLo
            pp.append(nm((la, lo), t[:2]))
        pers.append(pp)
        wins.append((file, arr, i, first, truth, fc, tseg))
    return np.array(errs), np.array(pers), wins


def main():
    args = sys.argv[1:]
    if "--hf" in args:
        hf_blind(load_model())
        return
    n = 8
    if "--n" in args:  # --n N: larger sample for a stable estimate (default 8 = the protocol)
        k = args.index("--n")
        n = int(args[k + 1])
        args = args[:k] + args[k + 2:]
    seed = int(args[0]) if args else 7
    os.makedirs(OUT_DIR, exist_ok=True)
    model = load_model()
    err, p, wins = blind_errors(model, seed, n)
    for idx, (file, arr, i, first, truth, fc, tseg) in enumerate(wins):
        print(f"\n=== {file.split('_')[1][:2]} storm {idx+1} (window @ {arr[i-1,0]:.2f}N {arr[i-1,1]:.2f}E) ===")
        print(f"{'step':<5}{'truth lat':<11}{'fc lat':<11}{'err nm':<8}{'truth lon':<11}{'fc lon':<11}")
        for k, t in enumerate(truth):
            e = err[idx, k]
            print(f"F{k+1:<4}{t[0]:<11.3f}{fc[k][0]:<11.3f}{e:<8.1f}{t[1]:<11.3f}{fc[k][1]:<11.3f}")
        write_csv(os.path.join(OUT_DIR, f"test_storm_{idx+1}.csv"), first, tseg[:HIST])
    print(f"\nMEAN forecast error per step: {err.mean():.1f} nm ({err.mean()/60:.2f} deg)")
    print(f"max: {err.max():.1f} nm")
    print("per-step mean nm  model:      " + "  ".join(f"F{k+1} {err[:,k].mean():.1f}" for k in range(FUT)))
    print("per-step mean nm  persistence:" + "  ".join(f"F{k+1} {p[:,k].mean():.1f}" for k in range(FUT)))
    print(f"persistence MEAN error per step (same windows): {p.mean():.1f} nm ({p.mean()/60:.3f} deg)")
    print(f"\nCSVs written to {OUT_DIR}/ (load into tab 2; run tab 3 model, compare with the table above)")


if __name__ == "__main__":
    main()
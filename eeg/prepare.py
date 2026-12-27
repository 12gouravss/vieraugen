"""Turn the driving recordings into labelled examples.

Usage: python eeg/prepare.py FOLDER examples.npz     (FOLDER holds the .set.zip files as downloaded, or unpacked .set and .fdt files)

Label (as is common for this dataset): the reaction time to a lane drift shows how alert the driver was.
'Alert time' is the 5th percentile of a session's valid reaction times. An example is
  alert if its own and the recent (90 s) reaction times are below 1.5 x alert time,
  tired if both are above 2.5 x alert time. Everything between is left out.
Input is only the three seconds BEFORE each drift, so the model never sees the reaction itself.
"""
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import mne
import numpy as np
from scipy.signal import resample_poly, welch

BANDS = {"delta": (1, 4), "theta": (4, 8), "alpha": (8, 13), "beta": (13, 30)}
RATE, SECONDS, CALIBRATION = 125, 3, 300


def band_power(x, rate=RATE):
    """Log power per channel and band. x: (channels, samples)."""
    f, p = welch(x, rate, nperseg=min(rate * 2, x.shape[-1]))
    return np.log(np.stack([p[..., (f >= a) & (f < b)].mean(-1) for a, b in BANDS.values()], -1) + 1e-12)


def session(path):
    raw = mne.io.read_raw_eeglab(path, preload=False, verbose="ERROR")
    # one channel at a time, so a two-hour recording fits into little memory
    step = int(raw.info["sfreq"]) // RATE
    wave = np.memmap(path.with_suffix(".fdt"), "<f4", "r", shape=(len(raw.ch_names), raw.n_times), order="F")
    data = np.stack([resample_poly(np.asarray(c, dtype="float64"), 1, step).astype("float32") for c in wave])
    data -= data.mean(0)                                    # average reference
    kinds = [a["description"] for a in raw.annotations]
    times = np.array([a["onset"] for a in raw.annotations])
    onset, reaction = [], []
    for i in range(len(kinds) - 1):
        if kinds[i] in ("251", "252") and kinds[i + 1] == "253" and times[i + 1] - times[i] > 0.2:
            onset.append(times[i])
            reaction.append(times[i + 1] - times[i])
    onset, reaction = np.array(onset), np.array(reaction)
    fast = np.quantile(reaction, 0.05)
    recent = np.array([reaction[(onset <= t) & (onset > t - 90)].mean() for t in onset])
    label = np.where((reaction < 1.5 * fast) & (recent < 1.5 * fast), 0,
                     np.where((reaction > 2.5 * fast) & (recent > 2.5 * fast), 1, -1))
    # personal baseline from the first five minutes; those minutes are not used as examples
    start = data[:, :CALIBRATION * RATE]
    pieces = [start[:, i:i + SECONDS * RATE] for i in range(0, start.shape[1] - SECONDS * RATE, SECONDS * RATE)]
    base = np.median([band_power(p) for p in pieces], 0)
    scale = np.median(np.abs(start), axis=1, keepdims=True) * 1.4826 + 1e-6
    keep = (label >= 0) & (onset > CALIBRATION + SECONDS)
    clips = np.stack([data[:, int(t * RATE) - SECONDS * RATE:int(t * RATE)] for t in onset[keep]])
    return dict(raw=(clips / scale).astype("float32"), power=np.stack([band_power(c) - base for c in clips]).astype("float32"),
                y=label[keep], t=onset[keep].astype("float32"), channels=raw.ch_names)


def sessions(folder):
    for path in sorted(folder.glob("*.set")):
        yield path.stem, session(path)
    for packed in sorted(folder.glob("*.set.zip")):
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(packed) as z:
            for name in z.namelist():
                if name.endswith((".set", ".fdt")):
                    with z.open(name) as a, open(Path(tmp) / Path(name).name, "wb") as b:
                        shutil.copyfileobj(a, b)
            path = next(Path(tmp).glob("*.set"))
            yield path.stem, session(path)


if __name__ == "__main__":
    parts, names = [], []
    for name, s in sessions(Path(sys.argv[1])):
        print(f"{name:16} alert {np.sum(s['y'] == 0):4}  tired {np.sum(s['y'] == 1):4}", flush=True)
        parts.append(s)
        names += [name] * len(s["y"])
    np.savez_compressed(sys.argv[2], **{k: np.concatenate([p[k] for p in parts if len(p["y"])]) for k in ("raw", "power", "y", "t")},
                        session=np.array(names), channels=np.array(parts[0]["channels"]))

"""Save the final model and the replay data for the app.

Usage: python eeg/export.py examples.npz /tmp/oof.npz
The replay uses predictions from models that never saw the person shown. The final model is trained on everybody.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train import linear, weights  # noqa: E402

d, o = np.load(sys.argv[1]), np.load(sys.argv[2])
y, session = d["y"], d["session"]
person = np.array([s[:3] for s in session])
m = linear().fit(d["power"].reshape(len(y), -1), y, logisticregression__sample_weight=weights(y, person))
scaler, model = m.steps[0][1], m.steps[1][1]
spread = d["raw"].std(-1)                                   # relative to the person's own calm baseline
quality = ((spread > 0.2) & (spread < 5)).mean(1)
out = dict(model=dict(channels=d["channels"].tolist(), bands=["delta", "theta", "alpha", "beta"], mean=scaler.mean_.round(5).tolist(),
                      scale=scaler.scale_.round(5).tolist(), weights=model.coef_[0].round(6).tolist(), bias=round(float(model.intercept_[0]), 6)),
           replay={s: dict(minute=(d["t"][session == s] / 60).round(2).tolist(), tired=o["linear_90s"][session == s].round(3).tolist(),
                           truth=y[session == s].tolist(), quality=quality[session == s].round(2).tolist()) for s in sorted(set(session))})
(Path(__file__).resolve().parent / "model.json").write_text(json.dumps(out))
p = m.predict_proba(d["power"].reshape(len(y), -1))[:, 1]
z = (d["power"].reshape(len(y), -1) - np.array(out["model"]["mean"])) / np.array(out["model"]["scale"])
q = 1 / (1 + np.exp(-(z @ np.array(out["model"]["weights"]) + out["model"]["bias"])))
print("largest difference after saving:", abs(p - q).max(), " lowest quality:", quality.min())

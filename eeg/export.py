"""Save the final model and the replay data for the app.

Usage: python eeg/export.py examples.npz /tmp/oof.npz
The replay uses predictions from models that never saw the person shown. The final model is trained on everybody.
Its input: log band power per channel (delta, theta, alpha, beta) minus the person's own first five minutes, see prepare.py.
"""
import json
import sys
from pathlib import Path

import numpy as np
from lightgbm import LGBMClassifier

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from train import weights  # noqa: E402

d, o = np.load(sys.argv[1]), np.load(sys.argv[2])
y, session, power = d["y"], d["session"], d["power"].reshape(len(d["y"]), -1)
person = np.array([s[:3] for s in session])
model = LGBMClassifier(n_estimators=200, learning_rate=0.03, num_leaves=7, min_child_samples=20, random_state=1, verbose=-1)
model.fit(power, y, sample_weight=weights(y, person)).booster_.save_model(HERE / "model.txt")
spread = d["raw"].std(-1)                                   # relative to the person's own calm baseline
quality = ((spread > 0.2) & (spread < 5)).mean(1)
(HERE / "replay.json").write_text(json.dumps({s: dict(
    minute=(d["t"][session == s] / 60).round(2).tolist(), tired=o["trees_90s"][session == s].round(3).tolist(),
    truth=y[session == s].tolist(), quality=quality[session == s].round(2).tolist()) for s in sorted(set(session))}))

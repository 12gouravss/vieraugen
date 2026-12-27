"""Leave-one-person-out test of three EEG models against a simple clock.

Usage: python eeg/train.py examples.npz
All choices (features, network, threshold 0.5) were fixed before looking at the test people.
"""
import json
import sys
from pathlib import Path

import numpy as np
import torch
from lightgbm import LGBMClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from torch import nn

HERE = Path(__file__).resolve().parent


class EEGNet(nn.Module):
    """Compact network for EEG (after Lawhern et al., 2018)."""

    def __init__(self, channels=30, samples=375, f1=8, d=2, f2=16, drop=0.5):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(1, f1, (1, 63), padding="same", bias=False), nn.BatchNorm2d(f1),
            nn.Conv2d(f1, f1 * d, (channels, 1), groups=f1, bias=False), nn.BatchNorm2d(f1 * d), nn.ELU(),
            nn.AvgPool2d((1, 4)), nn.Dropout(drop),
            nn.Conv2d(f1 * d, f1 * d, (1, 15), padding="same", groups=f1 * d, bias=False),
            nn.Conv2d(f1 * d, f2, 1, bias=False), nn.BatchNorm2d(f2), nn.ELU(),
            nn.AvgPool2d((1, 8)), nn.Dropout(drop), nn.Flatten(), nn.Linear(f2 * (samples // 32), 1))

    def forward(self, x):
        return self.net(x[:, None]).squeeze(1)


def weights(y, person):
    """Every person and class counts equally."""
    w = np.zeros(len(y))
    for p in set(person):
        for c in (0, 1):
            m = (person == p) & (y == c)
            if m.any():
                w[m] = 1 / m.sum()
    for c in (0, 1):
        w[y == c] /= w[y == c].sum()
    return w * len(y) / 2


def fit_net(x, y, w, seed, epochs=40):
    torch.manual_seed(seed)
    net, xt = EEGNet(x.shape[1], x.shape[2]), torch.from_numpy(np.clip(x, -10, 10))
    yt, wt = torch.tensor(y, dtype=torch.float32), torch.tensor(w, dtype=torch.float32)
    opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=1e-2)
    for _ in range(epochs):
        net.train()
        for b in torch.randperm(len(y)).split(64):
            opt.zero_grad()
            loss = (nn.functional.binary_cross_entropy_with_logits(net(xt[b]), yt[b], reduction="none") * wt[b]).mean()
            loss.backward()
            opt.step()
    net.eval()
    return net


def run_net(net, x):
    with torch.no_grad():
        return torch.sigmoid(net(torch.from_numpy(np.clip(x, -10, 10)))).numpy()


def smooth(p, t, session, seconds=90):
    """Average with the person's own predictions from the last 90 seconds (never from the future)."""
    return np.array([p[(session == s) & (t <= a) & (t > a - seconds)].mean() for a, s in zip(t, session)])


def linear():
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.01, max_iter=2000))


def main(path):
    d = np.load(path)
    y, t, session = d["y"], d["t"], d["session"]
    person = np.array([s[:3] for s in session])
    power = d["power"].reshape(len(y), -1)
    out = {k: np.zeros(len(y)) for k in ("clock", "linear", "trees", "network")}
    for p in sorted(set(person)):
        tr, te = person != p, person == p
        w = weights(y[tr], person[tr])
        out["clock"][te] = LogisticRegression().fit(t[tr, None] / 3600, y[tr], sample_weight=w).predict_proba(t[te, None] / 3600)[:, 1]
        out["linear"][te] = linear().fit(power[tr], y[tr], logisticregression__sample_weight=w).predict_proba(power[te])[:, 1]
        out["trees"][te] = LGBMClassifier(n_estimators=200, learning_rate=0.03, num_leaves=7, min_child_samples=20,
                                          random_state=1, verbose=-1, n_jobs=2).fit(power[tr], y[tr], sample_weight=w).predict_proba(power[te])[:, 1]
        out["network"][te] = np.mean([run_net(fit_net(d["raw"][tr], y[tr], w, s), d["raw"][te]) for s in range(3)], 0)
    for name in ("linear", "trees", "network"):
        out[name + "_90s"] = smooth(out[name], t, session)
    table = []
    for name, p in out.items():
        row = dict(model=name)
        for who in sorted(set(person)):
            m = person == who
            r = dict(alert_correct=round(float((p[m & (y == 0)] < 0.5).mean()), 3))
            if y[m].any():
                r |= dict(tired_found=round(float((p[m & (y == 1)] >= 0.5).mean()), 3),
                          balanced=round(balanced_accuracy_score(y[m], p[m] >= 0.5), 3), auc=round(roc_auc_score(y[m], p[m]), 3))
            row[who] = r
        both = [r for r in row.values() if isinstance(r, dict) and "auc" in r]
        row["mean_balanced"], row["mean_auc"] = (round(float(np.mean([r[k] for r in both])), 3) for k in ("balanced", "auc"))
        table.append(row)
        print(f"{name:12} balanced {row['mean_balanced']:.3f}  auc {row['mean_auc']:.3f}  ",
              {w: (r.get("balanced"), r.get("auc"), r["alert_correct"]) for w, r in row.items() if isinstance(r, dict)})
    (HERE / "results.json").write_text(json.dumps(dict(examples=len(y), tired=int(y.sum()), people=len(set(person)),
                                                       sessions=len(set(session)), models=table), indent=1))
    np.savez("/tmp/oof.npz", y=y, t=t, session=session, **out)


if __name__ == "__main__":
    main(sys.argv[1])

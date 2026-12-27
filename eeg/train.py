"""Leave-one-person-out test of EEG tiredness models against a simple clock.

Usage: python eeg/train.py examples.npz [--network]
Models 'clock', 'linear' and 'trees' are the ones fixed in the first test with four people, unchanged.
'chosen' picks the kind of input and its strength for each test person using ONLY the other people (nested test),
so its result is not flattered by trying many options.
"""
import json
import sys
from pathlib import Path

import numpy as np
from lightgbm import LGBMClassifier
from scipy.signal import butter, sosfiltfilt
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).resolve().parent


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


def smooth(p, t, session, seconds=90):
    """Average with the person's own predictions from the last 90 seconds (never from the future)."""
    return np.array([p[(session == s) & (t <= a) & (t > a - seconds)].mean() for a, s in zip(t, session)])


def connections(raw, rate=125):
    """How channels move together: matrix logarithm of the covariance in the theta, alpha and beta bands."""
    out, upper = [], np.triu_indices(raw.shape[1])
    for band in ((4, 8), (8, 13), (13, 30)):
        x = sosfiltfilt(butter(4, band, "band", fs=rate, output="sos"), np.clip(raw, -10, 10), axis=-1)
        cov = np.einsum("nct,ndt->ncd", x, x) / x.shape[-1]
        cov = 0.95 * cov + 0.05 * np.trace(cov, axis1=1, axis2=2)[:, None, None] / cov.shape[1] * np.eye(cov.shape[1])
        val, vec = np.linalg.eigh(cov)
        log = np.einsum("nij,nj,nkj->nik", vec, np.log(np.maximum(val, 1e-10)), vec)
        out.append(log[:, upper[0], upper[1]] * np.where(upper[0] == upper[1], 1, np.sqrt(2)))
    return np.concatenate(out, 1).astype("float32")


def linear(c=0.01):
    return make_pipeline(StandardScaler(), LogisticRegression(C=c, max_iter=300, tol=1e-3))


def fit(x, y, w, c):
    return linear(c).fit(x, y, logisticregression__sample_weight=w)


def score(y, p, person):
    """Mean over people of the balanced accuracy; people with only one class are left out."""
    return np.mean([balanced_accuracy_score(y[person == q], p[person == q] >= 0.5) for q in set(person) if len(set(y[person == q])) == 2])


def network(raw, y, person, folds=5, epochs=30):
    import torch
    from eegnet import fit_net, run_net
    torch.set_num_threads(2)
    out = np.zeros(len(y))
    for tr, te in GroupKFold(folds).split(raw, y, person):
        out[te] = run_net(fit_net(raw[tr], y[tr], weights(y[tr], person[tr]), 0, epochs), raw[te])
    return out


def main(path, with_network):
    d = np.load(path)
    y, t, session, raw = d["y"], d["t"], d["session"], d["raw"]
    person = np.array([s[:3] for s in session])
    power, conn = d["power"].reshape(len(y), -1), connections(raw)
    clock = t[:, None] / 3600
    inputs = {"power": power, "connections": conn, "both": np.hstack([power, conn]), "both+clock": np.hstack([power, conn, clock])}
    options = [(k, c) for k in inputs for c in (0.0003, 0.003)] + [("power", 0.01)]
    out, picked = {k: np.zeros(len(y)) for k in ("clock", "linear", "trees", "chosen")}, {}
    for p in sorted(set(person)):
        tr, te = np.flatnonzero(person != p), np.flatnonzero(person == p)
        w = weights(y[tr], person[tr])
        out["clock"][te] = LogisticRegression().fit(clock[tr], y[tr], sample_weight=w).predict_proba(clock[te])[:, 1]
        out["linear"][te] = fit(power[tr], y[tr], w, 0.01).predict_proba(power[te])[:, 1]
        out["trees"][te] = LGBMClassifier(n_estimators=200, learning_rate=0.03, num_leaves=7, min_child_samples=20, random_state=1,
                                          verbose=-1, n_jobs=2).fit(power[tr], y[tr], sample_weight=w).predict_proba(power[te])[:, 1]
        inner = {o: np.zeros(len(tr)) for o in options}
        for a, b in GroupKFold(5).split(tr, y[tr], person[tr]):
            wa = weights(y[tr][a], person[tr][a])
            for k, c in options:
                inner[k, c][b] = fit(inputs[k][tr[a]], y[tr[a]], wa, c).predict_proba(inputs[k][tr[b]])[:, 1]
        best = max(options, key=lambda o: score(y[tr], smooth(inner[o], t[tr], session[tr]), person[tr]))
        picked[p] = f"{best[0]}, C={best[1]}"
        out["chosen"][te] = fit(inputs[best[0]][tr], y[tr], w, best[1]).predict_proba(inputs[best[0]][te])[:, 1]
        print(p, picked[p], flush=True)
    if with_network:
        out["network"] = network(raw, y, person)
    for name in [k for k in out if k != "clock"]:
        out[name + "_90s"] = smooth(out[name], t, session)
    rng, table = np.random.default_rng(0), []
    base = None
    for name, p in out.items():
        people = {}
        for who in sorted(set(person)):
            m = person == who
            r = dict(alert_correct=round(float((p[m & (y == 0)] < 0.5).mean()), 3))
            if y[m].any():
                r |= dict(tired_found=round(float((p[m & (y == 1)] >= 0.5).mean()), 3),
                          balanced=round(balanced_accuracy_score(y[m], p[m] >= 0.5), 3), auc=round(roc_auc_score(y[m], p[m]), 3))
            people[who] = r
        acc = np.array([r["balanced"] for r in people.values() if "auc" in r])
        base = acc if name == "clock" else base
        draw = rng.integers(0, len(acc), (10000, len(acc)))
        row = dict(model=name, mean_balanced=round(acc.mean(), 3), interval=np.quantile(acc[draw].mean(1), [.025, .975]).round(3).tolist(),
                   better_than_clock=np.quantile((acc - base)[draw].mean(1), [.025, .5, .975]).round(3).tolist(),
                   mean_auc=round(float(np.mean([r["auc"] for r in people.values() if "auc" in r])), 3),
                   mean_alert_correct=round(float(np.mean([r["alert_correct"] for r in people.values()])), 3),
                   mean_tired_found=round(float(np.mean([r["tired_found"] for r in people.values() if "auc" in r])), 3), people=people)
        table.append(row)
        print({k: v for k, v in row.items() if k != "people"}, flush=True)
    (HERE / "results.json").write_text(json.dumps(dict(examples=len(y), tired=int(y.sum()), people=len(set(person)),
                                                       sessions=len(set(session)), picked=picked, models=table), indent=1))
    np.savez("/tmp/oof.npz", y=y, t=t, session=session, **out)


if __name__ == "__main__":
    main(sys.argv[1], "--network" in sys.argv)

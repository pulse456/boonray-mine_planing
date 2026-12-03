"""Fit a dueling Q gate to paired terminal returns and select on a separate shift."""

from hashlib import file_digest
import json
from pathlib import Path
from statistics import mean

import numpy as np
import torch
from torch import nn

HERE = Path(__file__).resolve().parent
INIT = (711, 727, 743)
CHECKPOINTS = (40, 100, 180)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


class Gate(nn.Module):
    def __init__(self, n):
        super().__init__()
        self.first = nn.Linear(n, 16)
        self.second = nn.Linear(16, 12)
        self.value = nn.Linear(12, 1)
        self.advantage = nn.Linear(12, 2)

    def forward(self, x):
        hidden = torch.relu(self.second(torch.relu(self.first(x))))
        adv = self.advantage(hidden)
        return self.value(hidden) + adv - adv.mean(1, keepdim=True)


def deltas(row):
    return {metric: row["WAIT"][metric] - row["CLEAR"][metric]
            for metric in ("utility", "waiting", "road", "facility", "dispatch", "coal", "spoil", "violations")}


def summarize(rows):
    changes = [deltas(row) for row in rows]
    totals = {metric: sum(d[metric] for d in changes) for metric in deltas(rows[0])} if rows else dict.fromkeys(
        ("utility", "waiting", "road", "facility", "dispatch", "coal", "spoil", "violations"), 0)
    return dict(n=len(rows), totals=totals, positive=sum(d["utility"] > 0 for d in changes),
                both_wait_lower=sum(d["road"] < 0 and d["waiting"] < 0 for d in changes),
                merged=sum(len(r["WAIT"]["batch"]) > 1 for r in rows),
                merged_and_changed=sum(len(r["WAIT"]["batch"]) > 1 and r["changed"] for r in rows),
                observed_horizon_violations=sum(r["WAIT"]["violations"] for r in rows),
                mean_wait_s=mean(r["WAIT"]["hold_s"] or 0 for r in rows) if rows else 0)


def grouped(rows):
    return {group: summarize([r for r in rows if r["group"] == group]) for group in sorted({r["group"] for r in rows})}


def load_rows(seeds, split):
    files = [read_json(HERE / "branches" / f"{seed}.json") for seed in seeds]
    assert all(r["split"] == split for r in files)
    return [row for file in files for row in file["rows"]]


def fit():
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(1)
    design = read_json(HERE / "design.json")
    train_seeds, validation_seeds = design["training"], design["validation"]
    training, valid = load_rows(train_seeds, "train"), load_rows(validation_seeds, "validation")
    x = np.array([r["features"] for r in training])
    xval = np.array([r["features"] for r in valid])
    center, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale < .05] = 1.
    normalize = lambda a: torch.tensor(np.clip((a-center)/scale, -8., 8.), dtype=torch.float32)
    x, xval = normalize(x), normalize(xval)
    delta = np.array([r["net_wait"] for r in training])
    unit = max(1., float(np.percentile(np.abs(delta), 80)))
    # Both Monte Carlo terminal returns are known for each decision. Center
    # away the shared return so the fit focuses on the WAIT-CLEAR difference.
    target = torch.tensor(np.column_stack((-delta, delta)) / (2*unit), dtype=torch.float32)
    candidates = []
    best = None
    for initialization in INIT:
        torch.manual_seed(initialization)
        learner = Gate(x.shape[1])
        optimizer = torch.optim.AdamW(learner.parameters(), lr=.008, weight_decay=.02)
        for epoch in range(1, CHECKPOINTS[-1]+1):
            optimizer.zero_grad()
            loss = nn.functional.smooth_l1_loss(learner(x), target)
            loss.backward()
            optimizer.step()
            if epoch not in CHECKPOINTS:
                continue
            with torch.no_grad():
                prediction = (learner(xval)[:, 1]-learner(xval)[:, 0]).numpy()*unit
            for threshold in (0., .25, .5, 1., 2., 5., max(5., float(prediction.max())+.01)):
                selected = [r for r, p in zip(valid, prediction) if p > threshold]
                metrics = summarize(selected)
                d = metrics["totals"]
                eligible = d["coal"] >= 0 and d["spoil"] >= 0 and not metrics["observed_horizon_violations"]
                score = (eligible, d["utility"], -d["waiting"], -d["road"], -metrics["n"], -epoch)
                detail = dict(initialization=initialization, epoch=epoch, threshold=threshold, eligible=eligible,
                              training_loss=float(loss.detach()), validation=metrics)
                candidates.append(detail)
                if best is None or score > best[0]:
                    def serialize(layer):
                        return layer.weight.detach().numpy().T.tolist(), layer.bias.detach().tolist()
                    w1, b1 = serialize(learner.first)
                    w2, b2 = serialize(learner.second)
                    wa, ba = serialize(learner.advantage)
                    wv, bv = serialize(learner.value)
                    model = dict(w1=w1, b1=b1, w2=w2, b2=b2, wa=wa, ba=ba, wv=wv, bv=bv,
                                 mean=center.tolist(), scale=scale.tolist(), unit=unit, threshold=threshold,
                                 selected=detail)
                    best = (score, model)
    model = best[1]
    with (HERE / "train.py").open("rb") as stream:
        model["trainer_sha256"] = file_digest(stream, "sha256").hexdigest()
    write_json(HERE / "training_report.json", dict(
        training=train_seeds, validation=validation_seeds, train_summary=summarize(training),
        validation_summary=summarize(valid), train_groups=grouped(training), validation_groups=grouped(valid),
        candidates=candidates, selected=model["selected"],
    ))
    write_json(HERE / "model.json", model)
    print("Frozen offline dueling gate", model["selected"], flush=True)


if __name__ == "__main__":
    fit()

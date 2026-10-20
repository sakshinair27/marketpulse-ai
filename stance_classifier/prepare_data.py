"""
Builds a claim-stance training set from the CLIMATE-FEVER dataset
(Diggelmann et al., 2020 — github.com/tdiggelm/climate-fever-dataset).

CLIMATE-FEVER pairs each claim with several evidence sentences, each
independently labeled SUPPORTS / REFUTES / NOT_ENOUGH_INFO by annotators.
We flatten that into (claim, evidence, label) rows — exactly the
(claim, source_text) -> stance shape MarketPulse AI's verification step
needs — and remap NOT_ENOUGH_INFO -> NEUTRAL to match our 3-class scheme.

The raw dataset is heavily skewed toward NOT_ENOUGH_INFO/NEUTRAL, so we
cap each class at `cap` examples (real data, just class-balanced
subsampling — standard practice, not fabrication) before splitting.
"""
import json
import random
from pathlib import Path

import pandas as pd

random.seed(42)

LABEL_MAP = {
    "SUPPORTS": "SUPPORTS",
    "REFUTES": "REFUTES",
    "NOT_ENOUGH_INFO": "NEUTRAL",
}

def load_rows(path: str) -> list[dict]:
    rows = []
    with open(path) as f:
        for line in f:
            obj = json.loads(line)
            claim = obj["claim"]
            for ev in obj["evidences"]:
                raw_label = ev["evidence_label"]
                if raw_label not in LABEL_MAP:
                    continue
                rows.append({
                    "claim": claim,
                    "evidence": ev["evidence"],
                    "label": LABEL_MAP[raw_label],
                })
    return rows


def main():
    rows = load_rows("data/climate-fever.jsonl")
    by_label: dict[str, list[dict]] = {}
    for r in rows:
        by_label.setdefault(r["label"], []).append(r)

    print("raw counts:", {k: len(v) for k, v in by_label.items()})

    cap = 800  # balance classes; REFUTES is the smallest at 802 real examples
    balanced = []
    for label, items in by_label.items():
        random.shuffle(items)
        balanced.extend(items[:cap])
    random.shuffle(balanced)

    df = pd.DataFrame(balanced)
    print("balanced counts:\n", df["label"].value_counts())

    n = len(df)
    n_train = int(n * 0.8)
    n_val = int(n * 0.1)
    train_df = df.iloc[:n_train]
    val_df = df.iloc[n_train:n_train + n_val]
    test_df = df.iloc[n_train + n_val:]

    Path("data").mkdir(exist_ok=True)
    train_df.to_csv("data/train.csv", index=False)
    val_df.to_csv("data/val.csv", index=False)
    test_df.to_csv("data/test.csv", index=False)

    print(f"train={len(train_df)} val={len(val_df)} test={len(test_df)}")


if __name__ == "__main__":
    main()

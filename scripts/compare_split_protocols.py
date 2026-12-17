"""Experiment 2: fixed-seed nested curve vs source splits on the audited pilot."""
import argparse
import hashlib
import json
import platform
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from sklearn.model_selection import StratifiedKFold
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from echemdb_ml_pipeline import nested as cv

BASE = ROOT / "outputs/stage3_nested_sce_release092_sensitivity_v1"


def curve_splits(frame):
    def split(y, k, offset):
        return StratifiedKFold(k, shuffle=True, random_state=cv.SEED + offset).split(y, y)

    y = frame.classe_alvo
    for fold, (train, test) in enumerate(split(y, 3, 0), 1):
        yield train, test, list(split(y.iloc[train], 2, fold))


def run(base, out):
    frame = pd.read_csv(base / "cohort.csv", float_precision="round_trip")
    y = frame.classe_alvo
    cols = ["id_entrada", "hash_curva", "source_group", "classe_alvo"]
    if (len(frame) != 43 or y.value_counts().to_dict() != {"Au": 32, "Ag": 11}
            or frame.source_group.nunique() != 9 or frame[cols].isna().any().any()
            or not frame.hash_curva.is_unique or not frame.id_entrada.is_unique):
        raise ValueError("Invalid pilot cohort")
    X = frame[cv.CORE_FEATURES]
    records, exposure, partitions, decisions = [], [], [], []
    for protocol, splits in [("source", cv.make_splits(frame)), ("curve", curve_splits(frame))]:
        for fold, (train, test, inner) in enumerate(splits, 1):
            context = dict(protocol=protocol, outer_fold=fold)
            for k, (a, b) in enumerate([(train, test)] + [(train[i], train[j]) for i, j in inner]):
                dev, val = frame.iloc[a], frame.iloc[b]
                seen = val.source_group.isin(dev.source_group)
                if (len(dev) < 9 or dev.classe_alvo.nunique() != 2 or val.classe_alvo.nunique() != 2
                        or set(a) & set(b) or (protocol == "source" and seen.any())):
                    raise ValueError((context, k))
                exposure.append(dict(**context, inner_fold=k, n=len(b), Ag=sum(val.classe_alvo=="Ag"),
                                     Au=sum(val.classe_alvo=="Au"), sources=val.source_group.nunique(),
                                     shared_sources=val[seen].source_group.nunique(), seen=int(seen.sum())))
                for role, subset in [("train", dev), ("validation" if k else "test", val)]:
                    partitions.extend(dict(**context, inner_fold=k, role=role, id_entrada=i)
                                      for i in subset.id_entrada)
            models, ensembles, scores, selected = cv.fit_internal(X.iloc[train], y.iloc[train], inner)
            decisions.append(dict(**context, selected=selected, scores=scores))
            bundle = dict(features=cv.CORE_FEATURES, labels=sorted(set(y.iloc[train])),
                          models=models, ensembles=ensembles, selected=selected)
            for name, predictions in cv.predict_bundle(bundle, X.iloc[test]).items():
                for idx, pred in zip(test, predictions):
                    row = frame.iloc[idx]
                    records.append(dict(**context, model=name, selected_internal=selected,
                                        id_entrada=row.id_entrada, source_group=row.source_group,
                                        expected=row.classe_alvo, predicted=pred))
            print(protocol, fold, selected, flush=True)
    pred = pd.DataFrame(records)
    parts = pd.DataFrame(partitions)
    for data, name in [(pred, "predictions"), (parts, "partitions")]:
        ref = pd.read_csv(base / (name + ".csv"))
        actual = data.loc[data.protocol=="source", ref.columns]
        pd.testing.assert_frame_equal(actual.reset_index(drop=True), ref)
    summary, folds = [], []
    for (protocol, model), rows in pred.groupby(["protocol", "model"], sort=False):
        if len(rows) != 43 or not rows.id_entrada.is_unique:
            raise ValueError("Incomplete outer predictions")
        summary.append(dict(protocol=protocol, model=model, **cv.metrics(rows.expected, rows.predicted)))
        for fold, sub in rows.groupby("outer_fold"):
            folds.append(dict(protocol=protocol, model=model, outer_fold=fold,
                              **cv.metrics(sub.expected, sub.predicted)))
    auto = pred[pred.model=="auto_organizer"]
    paired = auto.pivot(index=["id_entrada", "expected"], columns="protocol", values="predicted").reset_index()
    files = [Path(__file__), Path(cv.__file__), base/"cohort.csv", base/"partitions.csv", base/"predictions.csv"]
    manifest = dict(seed=cv.SEED, inner_seed="seed + outer_fold (1-based)", features=cv.CORE_FEATURES,
                    python=platform.python_version(), sklearn=sklearn.__version__, pandas=pd.__version__,
                    numpy=np.__version__, os=platform.platform(), grouped_reference_match=True,
                    sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    out.mkdir(parents=True, exist_ok=False)
    for name, data in dict(summary=summary, folds=folds, exposure=exposure, partitions=parts,
                           predictions=pred, automatic_paired=paired).items():
        pd.DataFrame(data).to_csv(out / (name+".csv"), index=False)
    for name, data in [("manifest", manifest), ("selection", decisions)]:
        (out / (name+".json")).write_text(json.dumps(data, indent=2), encoding="utf8")
    print(pd.DataFrame(summary).round(3).to_string(index=False))
    print(pd.DataFrame(exposure).to_string(index=False))
    print(pd.DataFrame(folds).query("model=='auto_organizer'").round(3))
    print(paired[paired.curve != paired.source])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=BASE)
    parser.add_argument("--output", type=Path, default=ROOT/"outputs/split_protocols_v1")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output directory")
    with threadpool_limits(limits=1):
        run(args.base, args.output)

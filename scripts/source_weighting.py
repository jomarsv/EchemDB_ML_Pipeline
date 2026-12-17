"""Experiment 3: rescore the fixed outer predictions, without fitting or selection."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from fractions import Fraction

ROOT = Path(__file__).resolve().parents[1]
LABELS = ("Ag", "Au")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def save(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: float(v) if isinstance(v, Fraction) else v for k,v in row.items()})


def require(condition, message):
    if not condition:
        raise ValueError(message)


def score(rows, cohort):
    by_source = defaultdict(list)
    folds = defaultdict(set)
    for r in rows:
        require(r["seen"] == "False" and r["predicted"] in LABELS, "Invalid grouped prediction")
        by_source[r["source"]].append(r)
        folds[r["source"]].add(r["fold"])
    require(len(rows) == 43 and {r["record"]:(r["source"], r["expected"]) for r in rows} == cohort,
            "Incomplete or mismatched cohort")
    require({r["fold"] for r in rows} == {"1","2","3"} and all(len(v)==1 for v in folds.values()),
            "Source split between folds")
    per_source = []
    for source, group in sorted(by_source.items()):
        label = group[0]["expected"]
        require(all(r["expected"] == label for r in group), "Mixed-class source")
        hits = sum(r["predicted"] == label for r in group)
        per_source.append(dict(source=source, label=label, n=len(group), hits=hits,
                               rate=Fraction(hits,len(group))))
    result = {}
    for label, sizes in [("Ag",[1,1,2,7]),("Au",[1,4,4,10,13])]:
        groups = [g for g in per_source if g["label"] == label]
        require(sorted(g["n"] for g in groups) == sizes, "Unexpected source composition")
        result["curve_"+label] = Fraction(sum(g["hits"] for g in groups),sum(sizes))
        result["source_"+label] = sum(g["rate"] for g in groups)/len(groups)
    result["curve_accuracy"] = Fraction(sum(g["hits"] for g in per_source),43)
    result["source_accuracy"] = sum(g["rate"] for g in per_source)/9
    result["curve_BA"] = (result["curve_Ag"] + result["curve_Au"])/2
    result["source_BA"] = (result["source_Ag"] + result["source_Au"])/2
    result["delta_pp"] = 100*(result["source_accuracy"]-result["curve_accuracy"])
    return result, per_source


def run(folder, output):
    paths = [folder/name for name in ("predictions.csv","metrics.csv")]
    predictions = read(paths[0])
    ref = {(r["protocol"],r["design"]):r for r in read(paths[1])}
    cohort = {r["record"]:(r["source"],r["expected"]) for r in predictions if r["protocol"]=="seeded"}
    require(len(cohort)==43, "Missing reference cohort")
    batches = defaultdict(list)
    for r in predictions:
        if r["protocol"] == "enumerated":
            batches[r["design"]].append(r)
    require(len(batches)==60, "Expected 60 eligible source partitions")
    results, details, partitions = [], [], set()
    for design, rows in sorted(batches.items()):
        scores, groups = score(rows, cohort)
        signature = tuple(sorted(tuple(sorted(r["source"] for r in rows if r["fold"]==fold))
                                 for fold in ("1","2","3")))
        require(signature not in partitions, "Repeated partition")
        partitions.add(signature)
        for new, old in [("curve_accuracy","accuracy"),("curve_BA","balanced_accuracy")]:
            require(abs(float(scores[new])-float(ref["enumerated",design][old])) < 1e-12,
                    "Mismatch against saved outer scores")
        results.append(dict(design=design, **scores))
        details.extend(dict(design=design, **g) for g in groups)
    summary = []
    for key in scores:
        values = [r[key] for r in results]
        summary.append(dict(metric=key, minimum=min(values), median=median(values), maximum=max(values)))
        print(key,*(round(float(s),6) for s in (min(values),median(values),max(values))))
    counts = Counter("lower" if r["delta_pp"]<0 else "higher" if r["delta_pp"]>0 else "equal"
                     for r in results)
    print(counts)
    output.mkdir(parents=True,exist_ok=True)
    save(output/"per_design.csv",results)
    save(output/"per_source.csv",details)
    save(output/"summary.csv",summary)
    manifest = dict(partitions=len(results), source_minus_curve=counts,
                    sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths+[Path(__file__)]})
    (output/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,default=ROOT/"outputs/split_stability_v1")
    parser.add_argument("--output",type=Path,default=ROOT/"outputs/source_weighting_v1")
    args = parser.parse_args()
    run(args.input,args.output)

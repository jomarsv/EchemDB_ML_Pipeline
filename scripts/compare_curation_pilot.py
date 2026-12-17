"""Compare saved historical and audited nested runs without refitting models."""
import csv
import hashlib
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
RUNS = [ROOT / "outputs" / ("stage3_nested_sce_" + suffix)
        for suffix in ("v1", "release092_sensitivity_v1")]
OUT = ROOT / "outputs" / "curation_sensitivity"
FIG = ROOT / "manuscript_softwarex" / "figures" / "fig03_curation_sensitivity.pdf"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def index(rows, *fields):
    result = {tuple(row[f] for f in fields): row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"Duplicate key: {fields}")
    return result


def save(name, rows):
    with (OUT / name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def compare():
    a, b = [json.loads((p / "manifest.json").read_text(encoding="utf-8")) for p in RUNS]
    for field in ("features", "seed", "outer_folds", "inner_folds", "versions",
                  "code_sha256", "grids", "tie_order", "selection", "development_sha256"):
        check(a[field] == b[field], field)
    parts, other = [read(p / "partitions.csv") for p in RUNS]
    check(parts == other, "Partitions differ")
    train = {r["id_entrada"] for r in parts if r["outer_fold"] == "2"
             and r["inner_fold"] == "0" and r["role"] == "train"}
    old, new = [index(read(p / "cohort.csv"), "id_entrada") for p in RUNS]
    check(old.keys() == new.keys() and len(old) == 43, "Cohort mismatch")
    cells = []
    for key in sorted(old):
        for f in a["features"]:
            x, y = float(old[key][f]), float(new[key][f])
            check(math.isfinite(x) and math.isfinite(y), "Nonfinite predictor")
            cells.append(dict(record=key[0], feature=f, historical=x, audited=y,
                              differs=abs(x-y) > 1e-10 * max(1, abs(x), abs(y))))
    fields = ("id_entrada", "model")
    left, right = [index(read(p / "predictions.csv"), *fields) for p in RUNS]
    metrics = [index(read(p / "pooled_metrics.csv"), "model") for p in RUNS]
    check(left.keys() == right.keys() == {(i, m) for i, in old for m, in metrics[0]},
          "Incomplete predictions")
    pairs, summary = [], []
    for m, in metrics[0]:
        rows = []
        for i, in sorted(old):
            x, y = left[i, m], right[i, m]
            for field in ("expected", "outer_fold", "source_group"):
                check(x[field] == y[field], field)
            rows.append(dict(record=i, model=m, fold=x["outer_fold"], source=x["source_group"],
                             expected=x["expected"], historical=x["predicted"], audited=y["predicted"],
                             changed=x["predicted"] != y["predicted"]))
        pairs.extend(rows)
        hits = [sum(r[key] == r["expected"] for r in rows) for key in ("historical", "audited")]
        check(hits == [int(t[m,]["hits"]) for t in metrics], m)
        summary.append(dict(model=m, historical=hits[0], audited=hits[1],
                            changed=sum(r["changed"] for r in rows)))
    # Guard the specific fold and trace labels used in the manuscript figure.
    means = [c for c in cells if c["differs"] and c["feature"] == "j_media"]
    check({c["record"] for c in cells if c["differs"]} == {c["record"] for c in means}
          == {"jovic_1999_cyclic_247_f1_" + s for s in ("dashed", "solid")} <= train, "Training traces")
    test = ["pajkossy_1996_impedance_209_f1" + s + "_dotted" for s in "ab"]
    changed = [r for r in pairs if r["changed"]]
    check({r["record"] for r in changed} == set(test) and all(
        r["fold"] == "2" and r["record"] not in train and r["expected"] == "Au"
        and r["model"] in ("knn", "logistic") for r in changed), "Test traces")
    OUT.mkdir(exist_ok=True)
    save("predictors.csv", cells)
    save("predictions.csv", pairs)
    save("summary.csv", summary)
    save("inputs.csv", [dict(path=p.relative_to(ROOT).as_posix(),
                             sha256=hashlib.sha256(p.read_bytes()).hexdigest())
                        for folder in RUNS for name in ("manifest.json", "predictions.csv",
                        "cohort.csv", "partitions.csv", "pooled_metrics.csv") for p in [folder / name]])
    print(len(cells), sum(c["differs"] for c in cells), len(pairs), summary)
    plot(means, test, left, right)


def plot(means, test, left, right):
    plt.rcParams.update({"font.size": 10, "pdf.fonttype": 42})
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(7.4, 2.55), layout="constrained")
    colors = ["#ad4b16", "#006b70"]
    ax.set_title("(a) Training: Jovic (1999)", loc="left", weight="bold", fontsize=11)
    ax.axvline(0, color="0.65", ls=":", lw=1)
    for i, row in enumerate(means):
        x = [1000 * row[k] for k in ("historical", "audited")]
        ax.plot(x, [1-i]*2, color="0.6", lw=2)
        for j in range(2):
            ax.scatter(x[j], 1-i, marker=["o", "s"][j], color=colors[j], zorder=3,
                       label=["Historical", "Audited"][j] if not i else None)
    ax.set(yticks=[1, 0], yticklabels=["F1 dashed", "F1 solid"], ylim=(-.55, 1.95),
           xlim=(-2.4, 2.8), xlabel=r"Mean $j$ ($10^{-3}$ A m$^{-2}$)")
    ax.legend(loc="upper center", ncol=2, frameon=False, handletextpad=.2, columnspacing=.6)
    ax.spines[["top", "right"]].set_visible(False)
    bx.set_title("(b) Test: Pajkossy (1996)", loc="left", weight="bold", fontsize=11)
    bx.set(xlim=(0, 3), ylim=(0, 4))
    bx.axis("off")
    for j, title in enumerate(("Trace", "KNN", "Logistic")):
        bx.text(j+.5, 3.35, title, ha="center", weight="bold")
    for i, record in enumerate(test):
        bx.text(.5, 2.35-i, ["F1a", "F1b"][i], ha="center")
        for j, m in enumerate(("knn", "logistic")):
            x, y = [t[record, m]["predicted"] for t in (left, right)]
            bx.text(1.5+j, 2.35-i, f"{x} → {y}", ha="center",
                    color=colors[1] if x != y else "0.3", weight="bold" if x != y else "normal")
    bx.text(1.5, .35, "Historical → audited   |   Label: Au", ha="center", fontsize=9)
    fig.savefig(FIG, metadata={"CreationDate": None})
    fig.savefig(OUT / "preview.png", dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    compare()

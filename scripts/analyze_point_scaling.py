"""Descriptive cost per million input points from the verified Experiment 4 runs."""
import argparse
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MEASURES = ["seconds", "peak_mib"]


def fit(batch, metric):
    x = batch.input_points.to_numpy() / 1e6
    y = batch[metric].to_numpy()
    slope, intercept = np.polyfit(x, y, 1)
    errors = y - (intercept + slope*x)
    return dict(intercept=intercept, slope_per_million=slope,
                r2=1 - errors @ errors / ((y-y.mean()) @ (y-y.mean())),
                max_abs_residual=np.abs(errors).max())


def load(folder):
    runs = pd.read_csv(folder/"verified_runs.csv")
    inputs = pd.read_csv(folder/"inputs.csv")
    order = json.loads((folder/"order.json").read_text())
    if inputs.record.tolist() != order or len(set(order)) != 358:
        raise ValueError("Unexpected archive record order")
    expected = pd.MultiIndex.from_product([range(1,6),[10,50,100,200,332,358]])
    if not runs.set_index(["block","n"]).sort_index().index.equals(expected):
        raise ValueError("Expected five complete blocks of six sizes")
    totals = inputs.input_points.cumsum().to_numpy()
    np.testing.assert_array_equal(runs.input_points, totals[runs.n-1])
    if not ((runs.loaded==runs.n) & (runs.valid==runs.n) & (runs.seconds>0)
            & (runs.peak_mib>=runs.prepeak_mib)).all():
        raise ValueError("Unverified batch")
    return runs


def analyze(folder, out):
    runs = load(folder)
    med = runs.groupby("n")[["input_points", "output_bytes"] + MEASURES].median()
    med["points_per_second"] = med.input_points / med.seconds
    out.mkdir(parents=True,exist_ok=True)
    rows = []
    for metric in MEASURES:
        model = fit(med,metric)
        rows.append(dict(metric=metric, fit="medians", **model))
        med[metric+"_fitted"] = model["intercept"] + model["slope_per_million"]*med.input_points/1e6
        med[metric+"_residual"] = med[metric] - med[metric+"_fitted"]
        for n in med.index:
            rows.append(dict(metric=metric, fit="omit_"+str(n), **fit(med.drop(n),metric)))
        for block, data in runs.groupby("block"):
            rows.append(dict(metric=metric, fit="block_"+str(block), **fit(data,metric)))
    models = pd.DataFrame(rows)
    models.to_csv(out/"fits.csv",index=False)
    med.to_csv(out/"batches.csv")
    files = [folder/f for f in ("verified_runs.csv","inputs.csv","order.json")] + [Path(__file__)]
    manifest = dict(curves_points_r=float(np.corrcoef(med.index,med.input_points)[0,1]),
                    points_bytes_r=float(med.input_points.corr(med.output_bytes)),
                    sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2))
    print(models.round(6).to_string(index=False))
    print(manifest["curves_points_r"],manifest["points_bytes_r"],med.points_per_second.round().tolist())
    plot(runs,med,out)


def plot(runs,med,out):
    plt.rcParams.update({"font.size":9,"pdf.fonttype":42})
    fig,axes = plt.subplots(1,2,figsize=(7.3,3.25),layout="constrained")
    for ax,metric,title,ylabel in zip(axes,MEASURES,["(a) Batch processing","(b) Process memory"],
                                     ["Elapsed time (s)","Peak working set (MiB)"]):
        ax.set_title(title,loc="left",weight="bold")
        ax.scatter(runs.input_points/1e6,runs[metric],s=18,color="#168780",alpha=.65,
                   edgecolors="none",label="Run")
        ax.plot(med.input_points/1e6,med[metric],ls="none",marker="o",mfc="none",mec="#152e42",
                markersize=6.5,label="Median",zorder=3)
        ax.plot(med.input_points/1e6,med[metric+"_fitted"],color="#a64116",lw=1.45,
                ls="--",label="Linear fit")
        ax.set(xlim=(0,1.07),xlabel="Input points (millions)",ylabel=ylabel)
        ax.set_ylim(0,runs[metric].max()*1.21)
        ax.grid(axis="y",color=".90",lw=.6)
        ax.set_axisbelow(True)
        ax.spines[["top","right"]].set_visible(False)
        ax.legend(loc="upper left",ncol=3,frameon=False,fontsize=8,columnspacing=.8,
                  handlelength=1.5,handletextpad=.35)
    fig.savefig(ROOT/"manuscript_softwarex/figures/curation_point_scaling.pdf",
                metadata={"CreationDate":None})
    fig.savefig(out/"preview.png",dpi=145)
    plt.close(fig)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,default=ROOT/"outputs/curation_benchmark_v2")
    parser.add_argument("--output",type=Path,default=ROOT/"outputs/point_scaling_v1")
    args=parser.parse_args()
    analyze(args.input,args.output)

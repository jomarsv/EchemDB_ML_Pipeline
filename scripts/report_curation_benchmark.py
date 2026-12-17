"""Validate input counts and plot serial curation costs; see benchmark_curation.py."""
import argparse
import csv
import io
import json
import zipfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from benchmark_curation import ARCHIVE, ROOT, SIZES, digest


def report(archive, folder):
    manifest = json.loads((folder/"manifest.json").read_text())
    names = json.loads((folder/"order.json").read_text())
    if digest(archive) != ARCHIVE or manifest["archive_sha256"] != ARCHIVE:
        raise ValueError("Wrong input archive")
    with zipfile.ZipFile(archive) as package:
        if len(names) != len(set(names)) or len(names) != max(SIZES):
            raise ValueError("Duplicate or missing inputs")
        counts = []
        for name in names:
            with package.open(name[:-5]+".csv") as stream:
                rows = csv.reader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline=""))
                next(rows)
                counts.append(sum(1 for row in rows if row))
    pd.DataFrame({"record":names, "input_points":counts}).to_csv(folder/"inputs.csv", index=False)
    raw = pd.read_csv(folder/"measurements.csv")
    expected = {(b,n) for b in range(1,manifest["repeats"]+1) for n in SIZES}
    if len(raw) != len(expected) or set(zip(raw.block,raw.n)) != expected:
        raise ValueError("Incomplete benchmark")
    if not ((raw.loaded == raw.n) & (raw.valid == raw.n) & (raw.peak_mib >= raw.prepeak_mib)
            & (raw.seconds > 0) & np.isclose(raw.curves_s, raw.n / raw.seconds)).all():
        raise ValueError("Unexpected count, timing or memory reading")
    # The first runner counted physical lines, including line breaks in BibTeX.
    if "clean_points" in raw and "csv_lines" not in raw:
        raw.rename(columns={"clean_points":"csv_lines"},inplace=True)
    raw["input_points"] = raw.n.map({n:sum(counts[:n]) for n in SIZES})
    raw["output_mib"] = raw.output_bytes / 2**20
    raw.to_csv(folder/"verified_runs.csv",index=False)
    columns = ["input_points","seconds","curves_s","peak_mib","initial_mib","output_mib"]
    summary = raw.groupby("n")[columns].agg(["median","min","max"])
    summary.columns = ["_".join(c) for c in summary.columns]
    summary.to_csv(folder/"verified_summary.csv")
    print(summary.iloc[:,[0,3,4,5,6,9,10,11,12,15]].round(3).to_string())
    plot(raw, summary, folder)


def plot(raw, summary, folder):
    plt.rcParams.update({"font.size":9,"pdf.fonttype":42})
    fig, axes = plt.subplots(1,2,figsize=(7.2,3.05),layout="constrained")
    for ax, field, color, title, ylabel in [
        (axes[0],"seconds","#006b70","(a) Batch processing","Elapsed time (s)"),
        (axes[1],"peak_mib","#9d481b","(b) Process memory","Peak working set (MiB)")]:
        ax.set_title(title,loc="left",weight="bold")
        ax.scatter(raw.n,raw[field],s=15,color=color,alpha=.5,linewidths=0)
        ax.plot(summary.index,summary[field+"_median"],color=color,lw=1.4,
                marker="o",markersize=4,markerfacecolor="white")
        ax.set(xlabel="Curves per batch",ylabel=ylabel,xticks=SIZES,xlim=(-7,376))
        ax.set_ylim(bottom=0)
        ax.tick_params(axis="x",labelrotation=40)
        ax.spines[["top","right"]].set_visible(False)
        ax.grid(axis="y",color="0.9",lw=.6)
        ax.set_axisbelow(True)
    fig.savefig(ROOT/"manuscript_softwarex/figures/fig05_curation_benchmark.pdf",
                metadata={"CreationDate":None})
    fig.savefig(folder/"preview.png",dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",type=Path,default=ROOT.parent/"echemdb-data-0.9.2.zip")
    parser.add_argument("--output",type=Path,default=ROOT/"outputs/curation_benchmark_v2")
    args=parser.parse_args()
    report(args.archive,args.output)

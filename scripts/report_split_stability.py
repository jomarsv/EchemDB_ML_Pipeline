"""Verify the saved outer predictions and summarize sensitivity to partition choice."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from compare_split_protocols import ROOT, BASE, cv


def report(out):
    pred = pd.read_csv(out/"predictions.csv", dtype={"design": str})
    designs = pd.read_csv(out/"designs.csv", dtype={"design": str})
    metrics = pd.read_csv(out/"metrics.csv", dtype={"design": str})
    splits = json.loads((out/"splits.json").read_text())
    cohort = pd.read_csv(BASE/"cohort.csv")
    baseline = pd.read_csv(BASE/"predictions.csv").query("model=='auto_organizer'").set_index("id_entrada")
    keys = ["protocol", "design"]
    scores, signatures = [], {}
    for (protocol, name), rows in pred.groupby(keys):
        if len(rows)!=43 or set(rows.record)!=set(cohort.id_entrada):
            raise ValueError("Incomplete OOF set")
        tests = []
        for fold, part in rows.groupby("fold"):
            train, test, inner = splits[part.fit.iloc[0]]
            if sorted(train+test)!=list(range(43)) or list(cohort.iloc[test].id_entrada)!=list(part.record):
                raise ValueError("Unexpected membership")
            tests.append(tuple(test))
            for a,b in [(train,test)]+[([train[j] for j in u],[train[j] for j in v]) for u,v in inner]:
                if protocol!="curve" and set(cohort.iloc[a].source_group)&set(cohort.iloc[b].source_group):
                    raise ValueError("Source overlap")
            if set(part.expected)!={"Ag","Au"} or not part.expected.equals(part.record.map(baseline.expected)):
                raise ValueError("Label mismatch")
        signatures.setdefault(protocol,set()).add(tuple(sorted(tests)))
        scores.append(cv.metrics(rows.expected,rows.predicted))
    print("Distinct outer partitions", {p:len(v) for p,v in signatures.items()})
    print("Pilot included:",signatures["seeded"]<=signatures["enumerated"])
    pd.testing.assert_frame_equal(pd.DataFrame(scores),metrics.sort_values(keys)[list(scores[0])].reset_index(drop=True))
    pred["correct"] = pred.predicted==pred.expected
    sel = pred.drop_duplicates(keys+["fold"]).groupby(["protocol","selected"]).size()
    sel.to_csv(out/"selection_counts.csv")
    stats = metrics.groupby("protocol")[["hits","accuracy","balanced_accuracy","macro_f1","seen"]].agg(["min","median","max"])
    stats.to_csv(out/"ranges.csv")
    print(stats.T.round(4), sel, sep="\n")
    grouped = pred[pred.protocol=="enumerated"]
    curves = grouped.groupby(["source","expected","record"]).correct.agg(["sum","count","mean"])
    curves.to_csv(out/"curve_stability.csv")
    print("Variable curves",sum(curves["mean"].between(0,1,inclusive="neither")))
    by_source = grouped.groupby(["expected","source","design"]).correct.mean()
    table = by_source.groupby(level=[0,1]).agg(["min","mean","max"])
    table["n"] = curves.groupby(level=[1,0]).size()
    table.to_csv(out/"source_stability.csv")
    print(table.round(3).to_string())
    names = grouped.groupby("source").record.first().str.split("_").str[:2].str.join(" ")
    plot(out,metrics,table,names)


def plot(out,metrics,table,names):
    plt.rcParams.update({"font.size":9,"pdf.fonttype":42})
    fig,(ax,bx) = plt.subplots(1,2,figsize=(7.4,3.3),layout="constrained")
    ax.set_title("(a) Correct predictions",loc="left",weight="bold")
    for p,color,offset,label in [("curve","#97531b",-.2,"Curve"),("enumerated","#006b70",.2,"Source")]:
        counts = metrics.loc[metrics.protocol==p,"hits"].value_counts(normalize=True)
        ax.bar(counts.index+offset,100*counts,width=.4,color=color,label=label)
    ax.set(xlabel="Correct labels out of 43",ylabel="Partitions (%)")
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True,nbins=7))
    ax.margins(y=.32)
    ax.legend(loc="upper center",ncol=2,frameon=False)
    bx.set_title("(b) Held-out sources",loc="left",weight="bold")
    labels=[]
    for i,((cls,source),row) in enumerate(table.iterrows()):
        labels.append(f"{cls} {names[source]} ({int(row.n)})")
        bx.plot([row["min"],row["max"]],[i,i],lw=2,color="#69acae")
        bx.plot(row["mean"],i,"o",color="#005458",ms=5)
    bx.set(yticks=range(len(labels)),yticklabels=labels,xlim=(-.04,1.04),
           xticks=[0,.25,.5,.75,1],xlabel="Fraction correct by source")
    bx.invert_yaxis()
    for a in [ax,bx]:
        a.spines[["right","top"]].set_visible(False)
    fig.savefig(ROOT/"manuscript_softwarex/figures/fig04_split_stability.pdf",metadata={"CreationDate":None})
    fig.savefig(out/"preview.png",dpi=145)
    plt.close(fig)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT/"outputs/split_stability_v1")
    report(parser.parse_args().output)

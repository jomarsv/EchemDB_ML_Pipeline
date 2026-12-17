"""Check the historical selection against both saved audits and render the cohort flow."""
import csv
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


def records(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    indexed = {r["id_entrada"]: r for r in rows}
    if len(indexed) != len(rows):
        raise ValueError(f"Duplicate identifiers in {path}")
    return indexed


def check(condition, message):
    if not condition:
        raise ValueError(message)


def audit():
    old = OUT / "stage3_nested_sce_v1"
    new = OUT / "stage3_nested_sce_release092_sensitivity_v1"
    tests = OUT / "scientific_v2/testes"
    base = records(old / "eligibility_audit.csv")
    updated = records(new / "eligibility_audit.csv")
    dev = records(tests / "atributos_treino_sem_teste.csv")
    held = records(tests / "amostras_teste_atributos.csv")
    density = records(tests / "atributos_treino_sem_teste_current_density.csv")
    check(not dev.keys() & held.keys() and dev.keys() | held.keys() == base.keys(), "Split mismatch")
    check(density.keys() == {i for i in dev if base[i]["tipo_sinal"] == "current_density"},
          "Signal mismatch")
    check(base.keys() == updated.keys() and all(base[i]["exclusion"] == updated[i]["exclusion"]
          for i in base), "Eligibility changed")
    sce = {i for i in density if base[i]["potential_reference"] == "SCE"}
    check(all(base[i]["reference_status"] == "declared_in_schema" for i in density), "Reference ambiguity")
    check(all(base[i]["duplicate_curve"].lower() == "false" for i in sce), "Duplicate pending review")
    groups = {}
    for i in sce:
        groups.setdefault(base[i]["classe_alvo"], set()).add(base[i]["source_group"])
    keep = {i for i in sce if len(groups[base[i]["classe_alvo"]]) >= 4}
    before, after = [records(p / "cohort.csv") for p in (old, new)]
    check(keep == before.keys() == after.keys() == {i for i in base if not base[i]["exclusion"]},
          "Cohort mismatch")
    check(all(before[i][k] == after[i][k] for i in keep for k in ("classe_alvo","source_group")),
          "Source or class changed")
    check(Counter(base[i]["classe_alvo"] for i in sce-keep) == {"Pt":10,"Co":1,"Ir":1},
          "Excluded classes changed")
    check(Counter(base[i]["classe_alvo"] for i in keep) == {"Ag":11,"Au":32}
          and len(groups["Ag"]) == 4 and len(groups["Au"]) == 5
          and groups["Ag"].isdisjoint(groups["Au"]), "Class support changed")
    check(Counter(r["tipo_sinal"] for r in held.values()) == {"current_density":67,"current":1},
          "Historical test composition changed")
    counts = list(map(len, [base,dev,density,sce,keep]))
    check(counts == [332,264,241,55,43], "Unexpected cohort sizes")
    return counts


def draw(counts):
    plt.rcParams.update({"pdf.fonttype":42,"font.size":10})
    fig = plt.figure(figsize=(7.1,5.1))
    ax = fig.add_axes([0,0,1,1], xlim=(0,710), ylim=(0,510))
    ax.axis("off")
    ink, teal, rust = "#162e39", "#00665e", "#87401c"
    ax.text(7,488,"Selection from EchemDB 0.8.4",color=ink,weight="bold",fontsize=11)
    ax.text(406,488,"Excluded at each step",color=rust,weight="bold",fontsize=11)
    labels = ["Historical records","Development records","Current density","Declared SCE reference","Eligible Ag/Au cohort"]
    reasons = ["Historical browser test","Current, not density","Other potential references","Fewer than four sources"]
    notes = ["67 current density, 1 current","Development records only","No scale conversion","10 Pt, 1 Co, 1 Ir"]
    def arrow(x1,y1,x2,y2):
        ax.annotate("",xy=(x2,y2),xytext=(x1,y1),
                    arrowprops=dict(arrowstyle="-|>",color="#476671",lw=1,shrinkA=0,shrinkB=0))
    for j,(n,label) in enumerate(zip(counts,labels)):
        y = 446 - j*80
        ax.add_patch(Rectangle((7,y-22),355,44,facecolor="#e6f4f1",edgecolor=teal,lw=.8))
        ax.text(43,y,str(n),color=teal,va="center",ha="center",weight="bold",fontsize=12)
        ax.text(83,y,label,color=ink,va="center",weight="bold")
        if j < 4:
            arrow(185,y-22,185,y-57)
            arrow(185,y-40,398,y-40)
            ax.text(406,y-33,f"{n-counts[j+1]}  {reasons[j]}",color=rust,weight="bold",va="center")
            ax.text(406,y-51,notes[j],color=ink,va="center",fontsize=9.5)
    ax.text(406,119,"11 Ag (4 sources), 32 Au (5 sources)",color=teal,weight="bold",fontsize=9.5)
    arrow(185,104,185,82)
    ax.add_patch(Rectangle((7,6),696,75,facecolor="#edf2f6",edgecolor=ink,lw=.8))
    ax.text(23,53,"EchemDB 0.9.2: update of feature rows for the same 43 curves",weight="bold",color=ink)
    ax.text(23,23,"Record identifiers, class labels and nine source groups retained.",color=ink)
    fig.savefig(ROOT/"manuscript_softwarex/figures/cohort_eligibility.pdf",metadata={"CreationDate":None})
    fig.savefig(OUT/"cohort_eligibility.png",dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    counts = audit()
    print("Verified cohort:", counts)
    draw(counts)

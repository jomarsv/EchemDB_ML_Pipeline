"""Rescore nested source assignments under alternative outer test-size constraints."""
import argparse
import hashlib
import json
import platform
from pathlib import Path

import pandas as pd
import numpy as np
import sklearn
from joblib import Parallel, delayed, parallel_config

from split_stability import BASE, ROOT, cv, enumerate_sources, fit, grouped
from source_weighting import read, require, save, score

WINDOWS = [(13, 15), (12, 16), (11, 17), (10, 18)]
ORIGINAL = ROOT / "outputs/split_stability_v1/predictions.csv"


def verify(f, parts):
    require(sorted(i for _, b, _ in parts for i in b) == list(range(len(f))), "Outer coverage")
    for a, b, inner in parts:
        require(sorted(i for _, v in inner for i in v) == list(range(len(a))), "Inner coverage")
        for u, v in [(a, b)] + [([a[i] for i in x], [a[i] for i in y]) for x,y in inner]:
            train, test = f.iloc[list(u)], f.iloc[list(v)]
            require(len(u) >= 9 and train.classe_alvo.nunique() == test.classe_alvo.nunique() == 2,
                    "Training size or class coverage")
            for k in ("id_entrada", "hash_curva", "source_group"):
                require(not set(train[k]) & set(test[k]), "Overlap: "+k)


def run(out, jobs):
    f = pd.read_csv(BASE/"cohort.csv",float_precision="round_trip")
    cohort = {r.id_entrada:(r.source_group,r.classe_alvo) for r in f.itertuples()}
    require(len(f)==len(cohort)==43 and f.hash_curva.is_unique and f.source_group.nunique()==9,
            "Unexpected cohort")
    reference = {(r["design"],r["record"]):(r["fold"],r["selected"],r["predicted"])
                 for r in read(ORIGINAL) if r["protocol"]=="enumerated"}
    require(len(reference)==2580, "Expected the original 60 partitions")
    out.mkdir(parents=True,exist_ok=False)
    registry, designs, audit = {}, {}, []
    for name, assignment in enumerate_sources(f):
        sizes = np.bincount(assignment)
        row = dict(design=name, n1=int(sizes[0]), n2=int(sizes[1]), n3=int(sizes[2]))
        for lo, hi in WINDOWS:
            row[f"size_{lo}_{hi}"] = bool(min(sizes)>=lo and max(sizes)<=hi)
        audit.append(row)
        if any(f.classe_alvo[assignment==i].nunique()!=2 for i in range(3)):
            row["status"]="outer coverage"
            continue
        try:
            parts = list(grouped(f, assignment, bounds=None))
        except ValueError as exc:
            if str(exc) not in ("inner size","inner coverage"):
                raise
            row["status"]=str(exc)
            continue
        verify(f, parts)
        row["status"]="included"
        designs[name]=[registry.setdefault(s,len(registry)) for s in parts]
    require(len(audit)==3025, "Incomplete enumeration")
    expected = {r["design"] for r in audit if r["size_12_16"] and r["status"]=="included"}
    require(expected=={d for d,_ in reference},"Original partitions differ")
    save(out/"eligibility.csv",audit)
    splits=list(registry)
    (out/"splits.json").write_text(json.dumps(dict(designs=designs,splits=splits)))
    print(len(designs),"eligible designs;",len(splits),"distinct fits",flush=True)
    with parallel_config(backend="loky",inner_max_num_threads=1):
        results=Parallel(n_jobs=jobs,verbose=5)(delayed(fit)(f,s) for s in splits)
    (out/"fits.json").write_text(json.dumps(results))
    predictions, scores, check = [], [], {}
    for name, indices in designs.items():
        rows=[]
        for fold, idx in enumerate(indices,1):
            result=results[idx]
            a,b,_=splits[idx]
            training=set(f.iloc[list(a)].source_group)
            for i,label in zip(b,result["predicted"]):
                r=f.iloc[i]
                rows.append(dict(design=name,fold=str(fold),selected=result["selected"],
                                 record=r.id_entrada, source=r.source_group,seen=str(r.source_group in training),
                                 expected=r.classe_alvo,predicted=label))
                if name in expected:
                    check[name,r.id_entrada]=(str(fold),result["selected"],label)
        metrics,_=score(rows,cohort)
        scores.append(dict(design=name,**metrics))
        predictions.extend(rows)
    require(check==reference,"Reference predictions or model choices differ")
    save(out/"predictions.csv",predictions)
    save(out/"scores.csv",scores)
    data=pd.read_csv(out/"scores.csv",dtype={"design":str}).set_index("design")
    summary=[]
    for tag in [f"size_{a}_{b}" for a,b in WINDOWS]+["unrestricted","outside_reference"]:
        eligible=[r for r in audit if (r[tag] if tag.startswith("size_") else
                  tag=="unrestricted" or not r["size_12_16"])]
        sub=data.loc[data.index.intersection([r["design"] for r in eligible])]
        actual=[r[k] for r in eligible if r["status"]=="included" for k in ("n1","n2","n3")]
        entry=dict(window=tag,candidates=len(eligible),n=len(sub),smallest=min(actual,default=None),
                   largest=max(actual,default=None),lower=int((sub.delta_pp<0).sum()),
                   Ag_lower=int((sub.curve_Ag<sub.curve_Au).sum()))
        for col in sub.columns:
            for stat in ["min","median","max"]:
                entry[col+"_"+stat]=getattr(sub[col],stat)()
        summary.append(entry)
    save(out/"summary.csv",summary)
    paths=[Path(__file__),Path(cv.__file__),BASE/"cohort.csv",ORIGINAL]+[
        ROOT/"scripts"/p for p in ("split_stability.py","source_weighting.py","compare_split_protocols.py")]
    manifest=dict(source_order=sorted(set(f.source_group)),seed=cv.SEED,verified_predictions=len(check),
                  python=platform.python_version(),sklearn=sklearn.__version__,numpy=np.__version__,
                  pandas=pd.__version__,sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2))
    print(pd.DataFrame(summary).filter(regex="^window$|^n$|^lower$|^Ag_lower$|median$|curve_accuracy_max").round(4).to_string(index=False))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT/"outputs/outer_size_sensitivity_v1")
    parser.add_argument("--jobs",type=int,default=6)
    args=parser.parse_args()
    run(args.output,args.jobs)

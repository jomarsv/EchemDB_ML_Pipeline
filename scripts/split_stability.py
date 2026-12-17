"""Nested split sensitivity. Run from the repository with the pinned pilot environment."""
import argparse
import hashlib
import itertools
import json
import platform
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
from joblib import Parallel, delayed, parallel_config
from sklearn.model_selection import StratifiedKFold, StratifiedGroupKFold

from compare_split_protocols import BASE, ROOT, cv

SEEDS = range(20260919, 20261019)


def key(train, test, inner):
    return tuple(train.tolist()), tuple(test.tolist()), tuple((tuple(a.tolist()), tuple(b.tolist())) for a,b in inner)


def conventional(f, seed):
    y = f.classe_alvo
    for i, (a,b) in enumerate(StratifiedKFold(3, shuffle=True, random_state=seed).split(f,y), 1):
        inner = StratifiedKFold(2, shuffle=True, random_state=seed+i).split(f.iloc[a],y.iloc[a])
        yield key(a,b,inner)


def enumerate_sources(f):
    # Canonical order removes the six permutations of the three fold labels.
    groups, codes = np.unique(f.source_group, return_inverse=True)
    for labels in itertools.product(range(3), repeat=len(groups)):
        if tuple(dict.fromkeys(labels)) != (0,1,2):
            continue
        assignment = np.array(labels)[codes]
        yield ''.join(map(str,labels)), assignment


def grouped(f, assignment, bounds=(12, 16)):
    if bounds is not None and not all(bounds[0] <= n <= bounds[1] for n in np.bincount(assignment)):
        raise ValueError("outer size")
    for i in range(3):
        a,b = np.where(assignment!=i)[0], np.where(assignment==i)[0]
        sub = f.iloc[a]
        if f.iloc[b].classe_alvo.nunique()!=2:
            raise ValueError("outer coverage")
        splitter = StratifiedGroupKFold(2, shuffle=True, random_state=cv.SEED+i+1)
        inner = list(splitter.split(sub,sub.classe_alvo,sub.source_group))
        for u,v in inner:
            if min(len(u),len(v)) < 9:
                raise ValueError("inner size")
            if min(sub.iloc[u].classe_alvo.nunique(),sub.iloc[v].classe_alvo.nunique())!=2:
                raise ValueError("inner coverage")
        yield key(a,b,inner)


def fit(f, split):
    a,b,inner = split
    x,y = f[cv.CORE_FEATURES],f.classe_alvo
    models, ensembles, scores, selected = cv.fit_internal(
        x.iloc[list(a)], y.iloc[list(a)], [(np.array(u),np.array(v)) for u,v in inner])
    bundle = dict(features=cv.CORE_FEATURES,labels=sorted(set(y.iloc[list(a)])),
                  models=models,ensembles=ensembles,selected=selected)
    pred = cv.predict_bundle(bundle,x.iloc[list(b)])["auto_organizer"]
    return dict(selected=selected,scores=scores,predicted=pred.tolist())


def run(out, jobs):
    f = pd.read_csv(BASE/"cohort.csv",float_precision="round_trip")
    if len(f)!=43 or not f.id_entrada.is_unique or not f.hash_curva.is_unique or f.source_group.nunique()!=9:
        raise ValueError("Unexpected cohort")
    out.mkdir(parents=True, exist_ok=False)
    registry, designs, audit = {}, [], []
    def add(protocol, name, splits):
        try:
            parts = list(splits)
        except ValueError as e:
            audit.append((protocol,name,str(e)))
            return
        if sorted(i for a,b,inner in parts for i in b)!=list(range(43)):
            raise ValueError("Outer coverage")
        for k,(a,b,inner) in enumerate(parts,1):
            for u,v in [(a,b)]+[(tuple(a[i] for i in t),tuple(a[i] for i in w)) for t,w in inner]:
                dev,val=f.iloc[list(u)],f.iloc[list(v)]
                if (len(u)<9 or set(u)&set(v) or min(dev.classe_alvo.nunique(),val.classe_alvo.nunique())<2
                        or (protocol!="curve" and set(dev.source_group)&set(val.source_group))):
                    raise ValueError("Invalid split")
            designs.append(dict(protocol=protocol,design=name,fold=k,fit=registry.setdefault((a,b,inner),len(registry))))
        audit.append((protocol,name,"included"))
    for seed in SEEDS:
        add("seeded",seed,(key(*s) for s in cv.make_splits(f,seed=seed)))
        add("curve",seed,conventional(f,seed))
    for name, assignment in enumerate_sources(f):
        add("enumerated",name,grouped(f,assignment))
    pd.DataFrame(audit,columns=["protocol","design","status"]).to_csv(out/"eligibility.csv",index=False)
    pd.DataFrame(designs).to_csv(out/"designs.csv",index=False)
    splits=list(registry)
    (out/"splits.json").write_text(json.dumps(splits))
    print(pd.DataFrame(audit).groupby([0,2]).size(),len(splits),"unique fits",flush=True)
    with parallel_config(backend="loky",inner_max_num_threads=1):
        results=Parallel(n_jobs=jobs,verbose=5)(delayed(fit)(f,s) for s in splits)
    (out/"fits.json").write_text(json.dumps(results))
    rows=[]
    for d in designs:
        a,b,_=splits[d["fit"]]
        trained=set(f.iloc[list(a)].source_group)
        result=results[d["fit"]]
        for i,p in zip(b,result["predicted"]):
            r=f.iloc[i]
            rows.append(dict(**d,selected=result["selected"],record=r.id_entrada,source=r.source_group,
                             seen=r.source_group in trained,expected=r.classe_alvo,predicted=p))
    pred=pd.DataFrame(rows)
    ref=pd.read_csv(BASE/"predictions.csv").query("model=='auto_organizer'").set_index("id_entrada")
    for _,part in pred[pred.protocol=="seeded"].groupby("design"):
        if not part.predicted.equals(part.record.map(ref.predicted)):
            raise ValueError("Seeded predictions differ from pilot")
    pred.to_csv(out/"predictions.csv",index=False)
    summary=[]
    for (protocol,design), part in pred.groupby(["protocol","design"]):
        summary.append(dict(protocol=protocol,design=design,seen=part.seen.sum(),
                            **cv.metrics(part.expected,part.predicted)))
    table=pd.DataFrame(summary)
    table.to_csv(out/"metrics.csv",index=False)
    files=[Path(__file__),Path(cv.__file__),BASE/"cohort.csv",BASE/"predictions.csv"]
    manifest=dict(python=platform.python_version(),sklearn=sklearn.__version__,numpy=np.__version__,
                  pandas=pd.__version__,model_seed=cv.SEED,groups=sorted(set(f.source_group)),
                  hash={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2))
    print(table.groupby("protocol")[["hits","balanced_accuracy","macro_f1","seen"]].describe().T)
    print(pred.drop_duplicates(["protocol","design","fold"]).groupby(["protocol","selected"]).size())


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT/"outputs/split_stability_v1")
    parser.add_argument("--jobs",type=int,default=6)
    args=parser.parse_args()
    run(args.output,args.jobs)

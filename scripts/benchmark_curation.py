"""Serial Windows batch benchmark. Run with the pinned pipeline environment."""
import argparse
import csv
import ctypes
import hashlib
import json
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "6093b6a2ac10792e8582f69441e883bed6ed4eb662036cb2441edfa064df0354"
SIZES = [10, 50, 100, 200, 332, 358]
SEED = 20260918


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def working_set():
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32),
                    ("peak", ctypes.c_size_t), ("current", ctypes.c_size_t),
                    ("remaining", ctypes.c_size_t * 6)]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError()
    return counters.current / 2**20, counters.peak / 2**20


def worker(folder):
    sys.path.insert(0, str(ROOT/"src"))
    from echemdb_ml_pipeline.pipeline import run_pipeline
    before, prepeak = working_set()
    start = time.perf_counter()
    result = run_pipeline(folder/"input", folder/"output", skip_models=True,
                          n_points=256, min_points=20, normalization="max_abs")
    seconds = time.perf_counter() - start
    _, peak = working_set()
    out = folder/"output"
    with (out/"dados_limpos.csv").open(encoding="utf-8-sig", newline="") as stream:
        # Physical lines include embedded line breaks in bibliographic fields.
        csv_lines = sum(1 for _ in stream) - 1
    print(json.dumps(dict(seconds=seconds, loaded=result["records_loaded"],
                          valid=result["valid_records"], csv_lines=csv_lines,
                          initial_mib=before, prepeak_mib=prepeak, peak_mib=peak,
                          output_bytes=sum(p.stat().st_size for p in out.iterdir() if p.is_file()))))


def run(archive, out):
    import winreg
    from importlib.metadata import version
    if digest(archive) != ARCHIVE:
        raise ValueError("Expected the checksum-verified EchemDB 0.9.2 archive")
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
        cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0]
    package = ROOT/"src/echemdb_ml_pipeline"
    manifest = dict(cpu=cpu, os=platform.platform(), python=platform.python_version(),
                    versions={k:version(k) for k in ("numpy","pandas","scikit-learn","matplotlib")},
                    archive_sha256=ARCHIVE, seed=SEED, sizes=SIZES, repeats=5,
                    code={p.name:digest(p) for p in [Path(__file__),*sorted(package.glob("*.py"))]})
    out.mkdir(parents=True, exist_ok=False)
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2))
    with zipfile.ZipFile(archive) as z:
        names = sorted(n for n in z.namelist() if n.startswith("data/generated/") and n.endswith(".json"))
        if len(names)!=358:
            raise ValueError("Unexpected number of curves")
        random.Random(SEED).shuffle(names)
        (out/"order.json").write_text(json.dumps(names,indent=2))
        for block in range(1,6):
            sizes = SIZES.copy()
            random.Random(SEED+block).shuffle(sizes)
            for n in sizes:
                with tempfile.TemporaryDirectory() as tmp:
                    for name in names[:n]:
                        for member in (name,name[:-5]+".csv"):
                            target = Path(tmp)/"input"/Path(member).relative_to("data/generated")
                            target.parent.mkdir(parents=True,exist_ok=True)
                            target.write_bytes(z.read(member))
                    data = subprocess.check_output([sys.executable,__file__,"--worker",tmp],text=True)
                    row = dict(block=block,n=n,**json.loads(data.strip().splitlines()[-1]))
                    if row["loaded"]!=n:
                        raise ValueError(row)
                    row["curves_s"]=n/row["seconds"]
                    path=out/"measurements.csv"
                    with path.open("a",newline="") as stream:
                        writer=csv.DictWriter(stream,fieldnames=list(row))
                        if stream.tell()==0:
                            writer.writeheader()
                        writer.writerow(row)
                    print(block,n,row["valid"],round(row["seconds"],3),round(row["peak_mib"],1),flush=True)
    summarize(out)


def summarize(out):
    with (out/"measurements.csv").open(newline="") as stream:
        rows=list(csv.DictReader(stream))
    summary=[]
    for n in SIZES:
        batch=[r for r in rows if int(r["n"])==n]
        if len(batch)!=5 or len({(r["valid"],r["csv_lines"]) for r in batch})!=1:
            raise ValueError("Inconsistent batch")
        item=dict(n=n,valid=int(batch[0]["valid"]),csv_lines=int(batch[0]["csv_lines"]))
        for field in ["seconds","peak_mib","curves_s","initial_mib","prepeak_mib"]:
            values=[float(r[field]) for r in batch]
            for func in [min,statistics.median,max]:
                item[field+"_"+func.__name__]=func(values)
        summary.append(item)
    with (out/"summary.csv").open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker",type=Path)
    parser.add_argument("--archive",type=Path,default=ROOT.parent/"echemdb-data-0.9.2.zip")
    parser.add_argument("--output",type=Path,default=ROOT/"outputs/curation_benchmark_v2")
    args=parser.parse_args()
    if args.worker:
        worker(args.worker)
    else:
        run(args.archive,args.output)

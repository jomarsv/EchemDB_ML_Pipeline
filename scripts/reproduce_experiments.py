"""Verify S1 v6 or reproduce experiments in a fresh, isolated directory."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def verify():
    manifest = json.loads((ROOT / "MANIFEST.json").read_text(encoding="utf8"))
    for name, expected in manifest["files"].items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Checksum mismatch: {name}")
    print("Verified", len(manifest["files"]), "files:", manifest["commit"])


def reproduce(args):
    import pandas as pd

    root = args.output.resolve()
    if root.is_relative_to(ROOT / "reference") or root.is_relative_to(ROOT / "src"):
        raise ValueError("Choose a fresh working directory outside reference and src")
    root.mkdir(parents=True, exist_ok=False)
    ref = ROOT / "reference"
    out = root / "outputs"
    (root / "manuscript_softwarex/figures").mkdir(parents=True)
    for folder in ("src", "scripts", "outputs", "reproducibility_capsule"):
        shutil.copytree(ROOT / folder, root / folder)

    def run(script, *options):
        subprocess.run([sys.executable, "scripts/" + script + ".py", *options],
                       cwd=root, check=True)

    def compare(folder, *names):
        for name in names:
            path = Path(folder) / (name + ".csv")
            pd.testing.assert_frame_equal(pd.read_csv(ref / path), pd.read_csv(out / path),
                                          rtol=1e-10, atol=1e-12, check_exact=False)
            print("Matched", path)

    if args.historical:
        old = "stage3_nested_sce_v1"
        new = "stage3_nested_sce_release092_sensitivity_v1"
        for name in (old, new):
            (out / name).rename(root / name)
        index = out / "scientific_v2/dados_brutos_indexados.csv"
        frame = pd.read_csv(index)
        base = args.historical.resolve()
        paths = [(base / name).resolve() for name in frame.arquivo_origem]
        if not all(p.is_relative_to(base) and p.with_suffix(".json").is_file() for p in paths):
            raise ValueError("Expected original 0.8.4 data/generated directory with JSON sidecars")
        frame["arquivo_origem"] = [str(p) for p in paths]
        frame.to_csv(index, index=False)
        run("run_nested_validation", "--output", out / old)
        run("run_nested_release092_sensitivity")
        for name in (old, new):
            for file in ("predictions.csv", "partitions.csv"):
                pd.testing.assert_frame_equal(pd.read_csv(root / name / file),
                                              pd.read_csv(out / name / file))
    run("plot_cohort_eligibility")
    run("compare_curation_pilot")
    compare("curation_sensitivity", "summary", "predictions", "predictors")
    run("compare_split_protocols")
    compare("split_protocols_v1", "automatic_paired", "predictions", "summary", "exposure")
    stability = "split_stability_v1"
    if args.refit:
        run("split_stability", "--jobs", str(args.jobs))
        compare(stability, "predictions", "metrics")
    else:
        shutil.copytree(ref / stability, out / stability)
    run("report_split_stability")
    run("source_weighting")
    compare("source_weighting_v1", "per_design", "summary")
    if args.refit:
        run("outer_size_sensitivity", "--jobs", str(args.jobs))
        compare("outer_size_sensitivity_v1", "scores", "summary", "predictions")
    else:
        scores = pd.read_csv(ref / "outer_size_sensitivity_v1/scores.csv", dtype={"design": str})
        if (len(scores) != 420 or scores.design.nunique() != 420
                or not (scores.curve_Ag < scores.curve_Au).all()):
            raise ValueError("Unexpected unrestricted partition results")
        print("Checked archived scores; no refit of the partition sweep")
    benchmark = "curation_benchmark_v2"
    if args.remeasure:
        run("benchmark_curation", "--archive", args.archive.resolve())
    else:
        shutil.copytree(ref / benchmark, out / benchmark)
    run("report_curation_benchmark", "--archive", args.archive.resolve())
    run("analyze_point_scaling")
    if not args.remeasure:
        compare(benchmark, "verified_summary", "verified_runs")
        compare("point_scaling_v1", "fits", "batches")
    print("Completed:", root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New folder; omit for checksum verification only")
    parser.add_argument("--archive", type=Path, help="EchemDB data-0.9.2.zip")
    parser.add_argument("--historical", type=Path, help="Rebuild both pilots with 0.8.4 data/generated")
    parser.add_argument("--refit", action="store_true", help="Refit Experiment 3 (expensive)")
    parser.add_argument("--remeasure", action="store_true", help="Repeat timings on Windows")
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    if args.output and not (args.archive and args.archive.is_file()):
        parser.error("Provide --archive with --output")
    if not args.output and (args.refit or args.remeasure or args.archive or args.historical):
        parser.error("Provide --output for a run")
    verify()
    if args.output:
        reproduce(args)

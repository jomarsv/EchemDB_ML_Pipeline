# EchemDB ML Pipeline: four computational experiments (S1 v6)

Use the extracted S1 v6 archive for these commands, not the wheel or a bare
Git checkout. MANIFEST.json identifies the source commit of v0.1.4 and the
SHA-256 of each payload file. The GitHub source has no research data.
The original examples, descriptor tests, browser review and pilot capsule
remain available separately in [S1 v5](https://doi.org/10.5281/zenodo.24748023)
and the [pilot deposit](https://doi.org/10.5281/zenodo.23270669).
The new supplement extends them; it does not repackage those deposits.

## Run

Use Python 3.12.7 on Windows 11 in a fresh environment. Download
[data-0.9.2.zip](https://zenodo.org/records/21412548/files/data-0.9.2.zip?download=1)
to the extracted S1 v6 root without unzipping it. The benchmark report
checks the original archive checksum. From that root:

```text
python scripts/reproduce_experiments.py
python -m pip install -r requirements.txt
python scripts/reproduce_experiments.py --archive data-0.9.2.zip --output run
```

Use a new output directory for each run. The default compares saved pilot
runs, refits the fixed-seed comparison, regenerates partition summaries
and source weighting from predictions, checks the unrestricted scores,
and recomputes the benchmark analysis from the 30 measured runs. It does
not repeat every model fit or measure new timings. Read the generated CSVs
in run/outputs and the plots in run/manuscript_softwarex/figures.
Optional flags can be combined with the last command:

- --historical PATH: supply the original EchemDB 0.8.4 data/generated directory
  containing the JSON sidecars to rebuild both pilots, comparing partitions
  and predictions. The 0.9.2 archive is not a substitute for these sidecars.
- --refit --jobs 2: repeat the expensive model fits for the partition sweep
  and verify the resulting predictions, metrics and window summaries.
- --remeasure: repeat the serial benchmark on Windows using its working-set
  API. Timings and memory depend on hardware and load; they are not expected
  to match exactly. Allow space for temporary batch outputs.

## Interpreting the files

The outputs directory contains processed inputs, development/test assignments
and the two pilot checkpoints. The 43 curves were selected from 0.8.4 and
matched to 0.9.2. Path fields arquivo_origem and metadata_path are relative
to data/generated. Historical manifests and inputs.csv record hashes at
execution time, before relocation or source line-ending changes; use the
top-level manifest for distributed files. Model binaries are not needed.

1. curation_sensitivity: compare_curation_pilot.py pairs predictions from
   historical and audited descriptors. Three labels change across kNN and
   logistic regression, none with automatic selection.
2. split_protocols_v1: compare_split_protocols.py contrasts curve and source
   splits. Both yield 39/43 correct under automatic selection; two labels differ.
3. split_stability_v1, source_weighting_v1 and outer_size_sensitivity_v1:
   split_stability.py, report_split_stability.py, source_weighting.py and
   outer_size_sensitivity.py cover 60 size-constrained and 420 unrestricted
   feasible grouped partitions. Median source-weighted accuracy is 73.7% for both.
4. curation_benchmark_v2 and point_scaling_v1: benchmark_curation.py,
   report_curation_benchmark.py and analyze_point_scaling.py use six sizes
   and five blocks. Use verified_summary.csv, not the historical summary.csv:
   clean_points in the as-run script counts physical CSV lines, including
   embedded newlines. The report counts input points from the source archive.
   At 358 curves: 1,018,370 points, median 36.25 s and 337.7 MiB.

Reference files are under reference/; figures/ contains the four full plots
including the eligibility diagram. These exploratory results are not external
validation. Software: MIT (LICENSE). Authors' processed tables and results:
CC BY 4.0. Cite the [EchemDB collection](https://github.com/echemdb/electrochemistry-data)
and original publications identified in the data. Third-party material
remains subject to its original terms.

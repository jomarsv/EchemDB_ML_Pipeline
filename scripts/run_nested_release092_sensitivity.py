"""Rerun the nested SCE pilot with audited 0.9.2 features for its fixed cohort."""
import argparse
import hashlib
import json
import platform
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'src'))
from run_nested_validation import prepare
from echemdb_ml_pipeline.nested import run_nested


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(
        description='Exploratory sensitivity rerun; substitutes audited release 0.9.2 features for the fixed 43-curve cohort.'
    )
    parser.add_argument('--output', type=Path,
                        default=ROOT / 'outputs/stage3_nested_sce_release092_sensitivity_v1')
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f'Refusing to overwrite existing run: {output}')

    base = ROOT / 'outputs/scientific_v2'
    candidate_path = ROOT / 'outputs/release_0_9_2_audit/atributos_voltamogramas.csv'
    audit_ids_path = ROOT / 'reproducibility_capsule/curve_id_audit.csv'
    original_output = ROOT / 'outputs/stage3_nested_sce_v1'
    required = [base / 'atributos_voltamogramas.csv',
                base / 'dados_brutos_indexados.csv',
                base / 'testes/atributos_treino_sem_teste_current_density.csv',
                base / 'testes/amostras_teste_atributos_current_density.csv',
                candidate_path, audit_ids_path,
                original_output / 'pooled_metrics.csv']
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError('Missing required input(s):\n' + '\n'.join(missing))

    reference_manifest = json.loads((original_output / 'manifest.json').read_text(encoding='utf-8'))
    expected_versions = reference_manifest.get('versions', {})
    actual_versions = {
        'python': platform.python_version(),
        'sklearn': sklearn.__version__,
        'numpy': np.__version__,
        'pandas': pd.__version__,
    }
    version_mismatches = {
        name: (expected_versions.get(name), actual_versions[name])
        for name in actual_versions
        if expected_versions.get(name) != actual_versions[name]
    }
    if version_mismatches:
        details = '; '.join(f'{name}: reference={expected}, current={actual}'
                            for name, (expected, actual) in version_mismatches.items())
        raise RuntimeError(
            'Runtime differs from the original nested pilot (' + details + '). '
            'Use the pinned reproducibility environment before comparing folds or metrics; '
            'do not change the random seed to force feasible folds.'
        )

    base_features = pd.read_csv(required[0])
    release_features = pd.read_csv(candidate_path)
    audited_ids = pd.read_csv(audit_ids_path)['curve_id'].astype(str).tolist()
    if len(audited_ids) != 43 or len(set(audited_ids)) != 43:
        raise ValueError('Expected exactly 43 unique audited curve IDs')
    for name, frame in [('scientific_v2', base_features), ('release 0.9.2 audit', release_features)]:
        if frame.id_entrada.astype(str).duplicated().any():
            raise ValueError(f'Duplicate id_entrada in {name}')
    base_index = base_features.set_index('id_entrada', drop=False)
    release_index = release_features.set_index('id_entrada', drop=False)
    missing_base = sorted(set(audited_ids) - set(base_index.index))
    missing_release = sorted(set(audited_ids) - set(release_index.index))
    if missing_base or missing_release:
        raise ValueError(f'Cohort IDs missing: scientific_v2={missing_base}; release092={missing_release}')
    if set(base_features.columns) != set(release_features.columns):
        raise ValueError('Feature-table schemas differ; refusing a partial or positional overlay')

    overlay = base_features.copy()
    overlay_index = overlay.set_index('id_entrada', drop=False)
    for curve_id in audited_ids:
        old, new = base_index.loc[curve_id], release_index.loc[curve_id]
        for field in ['material_eletrodo', 'classe_alvo', 'tipo_sinal',
                      'unidade_potencial_usada', 'unidade_sinal_usada', 'normalizado']:
            if str(old[field]) != str(new[field]):
                raise ValueError(f'Metadata changed for {curve_id}: {field}')
        for field in ['E_min', 'E_max']:
            if abs(float(old[field]) - float(new[field])) > 1e-10:
                raise ValueError(f'Potential bounds changed for {curve_id}: {field}')
        for column in overlay.columns:
            overlay_index.loc[curve_id, column] = new[column]
    overlay = overlay_index.reset_index(drop=True)

    with tempfile.TemporaryDirectory(prefix='echemdb_release092_sensitivity_') as temp_name:
        work = Path(temp_name)
        (work / 'testes').mkdir()
        overlay.to_csv(work / 'atributos_voltamogramas.csv', index=False)
        shutil.copy2(base / 'dados_brutos_indexados.csv', work / 'dados_brutos_indexados.csv')
        for filename in ['atributos_treino_sem_teste_current_density.csv',
                         'amostras_teste_atributos_current_density.csv']:
            shutil.copy2(base / 'testes' / filename, work / 'testes' / filename)

        original_cohort, _ = prepare(base)
        updated_cohort, eligibility = prepare(work)
        original_ids = set(original_cohort.id_entrada.astype(str))
        updated_ids = set(updated_cohort.id_entrada.astype(str))
        if original_ids != updated_ids or updated_ids != set(audited_ids):
            raise ValueError('Sensitivity cohort changed; original and updated cohort IDs must be identical')
        if not original_cohort.source_group.reset_index(drop=True).equals(
                updated_cohort.source_group.reset_index(drop=True)):
            raise ValueError('Source-group assignments changed; refusing non-comparable rerun')

        overlay_file = work / 'atributos_voltamogramas.csv'
        dev_file = work / 'testes/atributos_treino_sem_teste_current_density.csv'
        config = {
            'scope': 'Exploratory sensitivity analysis; same fixed 43-curve SCE cohort and nested source-group folds',
            'status_note': 'Not a replacement for the original reference run or a validation against the upstream generated archive',
            'feature_overlay_source': 'outputs/release_0_9_2_audit/atributos_voltamogramas.csv',
            'feature_overlay_rows': len(audited_ids),
            'feature_overlay_ids_sha256': hashlib.sha256('\n'.join(sorted(audited_ids)).encode()).hexdigest(),
            'mixed_feature_table_sha256': sha256(overlay_file),
            'original_scientific_v2_table_sha256': sha256(base / 'atributos_voltamogramas.csv'),
            'release_0_9_2_audit_table_sha256': sha256(candidate_path),
            'development_sha256': sha256(dev_file),
            'original_run': 'outputs/stage3_nested_sce_v1',
            'original_cohort_preserved': True,
            'preexisting_external_holdout_preserved_and_excluded': True,
        }
        summary = run_nested(updated_cohort, output, config)
        eligibility.to_csv(output / 'eligibility_audit.csv', index=False)
        pd.DataFrame({'id_entrada': sorted(audited_ids)}).to_csv(output / 'feature_overlay_ids.csv', index=False)

    baseline = pd.read_csv(original_output / 'pooled_metrics.csv')
    sensitivity = pd.read_csv(output / 'pooled_metrics.csv')
    print('BASELINE POOLED METRICS:')
    print(baseline.to_string(index=False))
    print('\nRELEASE 0.9.2 SENSITIVITY POOLED METRICS:')
    print(sensitivity.to_string(index=False))
    print(f'\nOUTPUT={output}')
    print('SENSITIVITY_RUN_COMPLETED=true')


if __name__ == '__main__':
    main()

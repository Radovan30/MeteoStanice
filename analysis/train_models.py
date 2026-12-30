"""Train PM2.5 models and evaluate them on a separate time period. Never edit deployed files."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import json
import tempfile

import joblib
import numpy as np
import pandas as pd

from detekce import model_export as forest
from detekce.data import grid, reference_labels
from detekce.d3_mezi_stanicemi import log_ratio
from detekce.d6_isolation_forest import FEATURES, features
from prepare_db_export import SAMPLE_COLUMNS, STATION_COLUMNS, read_table
import train_pm_tree as tree

STEP = pd.Timedelta('10min')
REQUIRED = 'StationId MeasuredAt CreatedAt Pm25 Pm1 Sps30Status HumidityPercent TypicalParticleSize BatteryVoltage'.split()


def arguments():
    parser = argparse.ArgumentParser(description='Trénink a časově oddělený test modelů PM2,5.')
    parser.add_argument('model', choices=['tree', 'iforest', 'both'])
    parser.add_argument('--samples', type=Path, required=True, help='CSV SensorSamples nebo SensorsSample')
    parser.add_argument('--stations', type=Path, required=True, help='CSV Stations')
    parser.add_argument('--annotations', type=Path, help='Volitelný export StationAnnotations')
    parser.add_argument('--from', dest='start', help='Začátek tréninku (UTC), jinak první celý interval')
    parser.add_argument('--train-to', required=True, help='Konec tréninku bez tohoto okamžiku')
    parser.add_argument('--test-from', required=True, help='Začátek testu, minimálně 3 h za koncem tréninku')
    parser.add_argument('--to', dest='stop', help='Konec testu (UTC), jinak poslední celý interval')
    parser.add_argument('--train-copies', type=int, default=40, help='Počet simulací každého typu při učení stromu')
    parser.add_argument('--test-copies', type=int, default=20, help='Počet testovacích simulací každého typu')
    parser.add_argument('--out', type=Path, default=Path(__file__).resolve().parent/'vysledky_modely')
    return parser.parse_args()


def periods(start, train_to, test_from, stop):
    times = [pd.to_datetime(x, utc=True) for x in (start, train_to, test_from, stop)]
    if not all(t == t.floor(STEP) for t in times):
        raise ValueError('Hranice musí ležet na celých desetiminutových intervalech.')
    a, b, c, d = times
    if not a < b or not c < d or c-b < pd.Timedelta('3h'):
        raise ValueError('Zkontrolujte pořadí období a alespoň tříhodinovou mezeru mezi učením a testem.')
    if d-c < pd.Timedelta('34h'):
        raise ValueError('Pro simulaci až 24h driftu s okraji použijte alespoň 34 h testu.')
    return (a, b), (c, d)


def load(args):
    stations = read_table(args.stations, STATION_COLUMNS)
    codes = stations.set_index('Id').StationCode
    if not codes.index.is_unique or not codes.is_unique:
        raise ValueError('Tabulka Stations obsahuje duplicitní identifikátory nebo kódy.')
    with args.samples.open(encoding='utf-8-sig') as f:
        header = 'MeasuredAt' in f.readline().split(',')
    df = pd.read_csv(args.samples, usecols=REQUIRED, low_memory=False,
                     **({} if header else {'header': None, 'names': SAMPLE_COLUMNS}))
    df['StationCode'] = df.StationId.map(codes)
    for k in ('MeasuredAt', 'CreatedAt'):
        df[k] = pd.to_datetime(df[k], utc=True, format='ISO8601')
    if df.empty or df.MeasuredAt.isna().any() or df.StationCode.isna().any():
        raise ValueError('Prázdný export, neznámé stanice nebo neplatné časy.')
    a = args.start or df.MeasuredAt.min().ceil(STEP)
    d = args.stop or (df.MeasuredAt.max()+pd.Timedelta('10s')).floor(STEP)
    train, test = periods(a, args.train_to, args.test_from, d)
    df = df.sort_values(['StationCode', 'MeasuredAt'])
    if args.annotations is not None and not args.annotations.is_file():
        raise ValueError('Soubor anotací neexistuje.')
    files = list(args.samples.parent.glob('StationAnnotations*.csv'))
    if not args.annotations and len(files) > 1:
        raise ValueError('Je zde více deníků. Vyberte jeden pomocí --annotations.')
    annotation = args.annotations or (files[0] if files else None)
    if annotation and not annotation.stat().st_size:
        raise ValueError('Prázdný soubor anotací.')
    if not annotation:
        print('Deník nebyl nalezen. Z referencí bude použito jen podpětí.', flush=True)
    labels = reference_labels(args.samples.parent, pd.DataFrame(), codes.to_dict(), {}, df,
                              annotation_file=annotation)
    df = df[df.MeasuredAt.between(train[0], test[1], inclusive='left')].reset_index(drop=True)
    if not (df.MeasuredAt == df.MeasuredAt.dt.floor('10s')).all():
        raise ValueError('Vzorky musí ležet na desetisekundové mřížce UTC.')
    if df.duplicated(['StationCode', 'MeasuredAt']).any():
        raise ValueError('Opakovaný čas stanice. Neslučujte překrývající se exporty.')
    groups = []
    for lo, hi in (train, test):
        part = df[df.MeasuredAt.between(lo, hi, inclusive='left')]
        groups.append(set(part.StationCode))
        if part.empty or part.MeasuredAt.min() != lo or part.MeasuredAt.max()+pd.Timedelta('10s') != hi:
            raise ValueError(f'Export nepokrývá oba okraje období {lo} až {hi}.')
    if groups[0] != groups[1] or len(groups[0]) != 3:
        raise ValueError('Je třeba mít v obou obdobích stejné tři stanice.')
    return df, train, test, labels, annotation


def save_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf8')


def train_forest(samples, labels, target):
    pm = grid(samples, 'Pm25')
    matrix = features(samples, pm, log_ratio(pm)[0])
    keep = forest.operational_mask(matrix, labels)
    if not keep.any() or not np.isfinite(matrix.loc[keep, FEATURES]).all().all():
        raise ValueError('Chybí platné vstupy pro Isolation Forest.')
    print('Trénuji Isolation Forest a převádím jej do ONNX…', flush=True)
    fitted = forest.fit(matrix[keep])
    meta = forest.save(fitted, target, 'provozni', matrix, keep,
                       {'vynechano_intervalu': int((~keep).sum())})
    print('Isolation Forest: uloženo', int(keep.sum()), 'intervalů, práh', meta['prah_skore'], flush=True)
    return fitted, meta


def train_tree(df, train, labels, copies, target):
    bg, pos = tree.build(df, train, True, labels=labels, copies=copies)
    model, spec = tree.fit(bg, pos, period=[str(t) for t in train])
    target.mkdir()
    save_json(target/'tree.json', spec)
    joblib.dump(model, target/'tree.joblib')
    print('Strom: uloženo', len(spec['Nodes']), 'uzlů', flush=True)
    return model, spec


def evaluate(args, root, df, test, labels, models):
    original, changes = tree.build(df, test, False, labels=labels, copies=args.test_copies)
    data = pd.concat([original.assign(kind='background', seed=0), changes])
    data.index.names = ['utc', 'station']
    data = data.reset_index()
    if 'tree' in models:
        model, spec = models['tree']
        data['proposal'] = model.predict(data[tree.COLUMNS])
        data['share'] = model.predict_proba(data[tree.COLUMNS]).max(axis=1)
        data['tree_alert'] = ((data.proposal != 'background') & (data.share >= spec['MinimumShare'])).astype(int)
        data[['utc','station',*tree.COLUMNS,'kind','seed','proposal','share']].to_csv(root/'evaluation.csv', index=False)
    if 'iforest' in models:
        model, meta = models['iforest']
        print('Kontroluji shodu exportu ONNX…', flush=True)
        raw = (root/'iforest_v1'/'model.onnx').read_bytes()
        scores, labels_onnx = forest.onnx_skore(raw, data, meta['onnx_offset'])
        ref = forest.skore(model, data)
        err = float(np.max(np.abs(scores-ref)))
        diff = int(np.sum((labels_onnx == -1) != (ref > meta['prah_skore'])))
        if not np.isfinite(err) or err > 1e-4 or diff:
            raise ValueError(f'Neshoda ONNX a Pythonu. Odchylka {err}, rozdílných rozhodnutí {diff}.')
        save_json(root/'iforest_v1'/'parity.json', dict(rows=len(data), max_error=err, different_labels=diff))
        data['forest_score'] = scores
        data['forest_alert'] = (labels_onnx == -1).astype(int)
    if len(models) == 2:
        data['hybrid_alert'] = data[['tree_alert', 'forest_alert']].max(axis=1)
    data.to_csv(root/'scored.csv', index=False)
    from training_metrics import report
    report(data, root, test)


def run(args):
    if not 1 <= args.train_copies <= 600 or args.test_copies < 1:
        raise ValueError('Počet trénovacích kopií musí být 1–600 a testovacích alespoň 1.')
    df, train, test, labels, annotation = load(args)
    if args.model != 'iforest' and train[1]-train[0] < pd.Timedelta('4D'):
        print('Krátké období. Všech šest simulací se s odstupy nemusí vejít.', flush=True)
    tag = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'_'+args.model
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out/tag
    print('Trénink', *train, 'test', *test, flush=True)
    # Publish a directory only after all selected models and their evaluation succeed.
    with tempfile.TemporaryDirectory(dir=args.out, prefix='.training-') as tmp:
        root = Path(tmp)/'result'
        root.mkdir()
        models = {}
        if args.model != 'tree':
            import onnxruntime, skl2onnx  # fail early if export dependencies are missing
            samples = df[df.MeasuredAt.between(*train, inclusive='left')].reset_index(drop=True)
            models['iforest'] = train_forest(samples, labels, root/'iforest_v1')
        if args.model != 'iforest':
            models['tree'] = train_tree(df, train, labels, args.train_copies, root/'pm25_tree_v1')
        save_json(root/'run.json', dict(model=args.model, samples=args.samples.name, stations=args.stations.name,
                  annotations=annotation.name if annotation else None, train_utc=list(map(str, train)),
                  test_utc=list(map(str, test)), train_copies=args.train_copies if 'tree' in models else 0,
                  test_copies_per_type=args.test_copies, test_seed_start=901, sklearn=tree.sklearn.__version__,
                  numpy=np.__version__, pandas=pd.__version__))
        evaluate(args, root, df, test, labels, models)
        root.rename(dest)
    print('Uloženo do', dest.resolve())
    return dest


if __name__ == '__main__':
    try:
        run(arguments())
    except (ValueError, RuntimeError, FileNotFoundError, ImportError) as error:
        raise SystemExit(f'Trénink se nezdařil. {error}') from error


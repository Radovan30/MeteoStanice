"""Experimental supervised PM2.5 classifier. Run from analysis/, supply export directory and output."""
from pathlib import Path
import json
import sys
import numpy as np
import pandas as pd
import sklearn
from sklearn.tree import DecisionTreeClassifier
from detekce.d3_mezi_stanicemi import log_ratio
from detekce.d6_isolation_forest import FEATURES, features
from detekce.data import grid
from detekce.semisynteza import inject, TYPY

COLUMNS = FEATURES + ['max_pm25', 'peak_above_median', 'median_abs_step']
KINDS = [k for k, v in TYPY.items() if v == 'senzor']
TRAIN = ('2026-12-21 23:00Z', '2026-12-28 04:10Z')
TEST = ('2026-12-28 07:40Z', '2026-12-30 02:00Z')
THRESHOLD = .8


def load(folder):
    codes = pd.read_csv(folder/'Stations_20.12.2026.csv').set_index('Id').StationCode
    df = pd.read_csv(folder/'SensorsSample_30.12.2026.csv', low_memory=False,
                     usecols='StationId MeasuredAt CreatedAt Pm25 Pm1 Sps30Status HumidityPercent TypicalParticleSize'.split())
    df['StationCode'] = df.StationId.map(codes)
    for k in ['MeasuredAt', 'CreatedAt']:
        df[k] = pd.to_datetime(df[k], utc=True, format='ISO8601')
    print('Last sample', df.MeasuredAt.max(), flush=True)
    return df.sort_values(['StationCode', 'MeasuredAt'])


def matrix(samples, pm):
    result = features(samples, pm, log_ratio(pm)[0])
    bins = pm.resample('10min')
    peak = bins.max()
    step = pm.groupby(pm.index.floor('10min')).diff().abs().resample('10min').median()
    for name, frame in zip(COLUMNS[6:], [peak, peak - bins.median(), step]):
        result[name] = [frame.at[t, s] for t, s in zip(result.index, result.stanice)]
    # Only consecutive finite samples represent a 10-second change.
    return result.dropna().set_index('stanice', append=True)[COLUMNS].astype('float32')


def build(df, period, training, *, labels=None, copies=None):
    start, stop = map(pd.Timestamp, period)
    s = df[df.MeasuredAt.between(start, stop, inclusive='left')].reset_index(drop=True)
    pm = grid(s, 'Pm25')
    if len(pm.columns) != 3 or pm.index.min() != start or pm.index.max() != stop-pd.Timedelta('10s'):
        raise ValueError(f'Pro {period} chybí tři stanice nebo krajní desetisekundový vzorek.')
    original = matrix(s, pm)
    references = pd.DataFrame() if labels is None else labels
    if not references.empty:
        from detekce.model_export import operational_mask
        original = original[operational_mask(original.reset_index('stanice'), references)]
    if not len(original) or not np.isfinite(original.to_numpy()).all():
        raise ValueError('Chybí použitelná data pro učení nebo test.')
    print(period, len(s), len(original), flush=True)
    rows = []
    # Each test copy contains only one fault. Copies are dependent, never distinct incidents.
    count = copies if copies is not None else (40 if training else 20)
    plans = ([(301+i, KINDS) for i in range(count)] if training else
             [(901+i, [KINDS[i % len(KINDS)]]) for i in range(count * len(KINDS))])
    for number, (seed, kinds) in enumerate(plans, 1):
        if number == 1 or number % 10 == 0:
            print(f'Simulace {number}/{len(plans)}', flush=True)
        copy, labels = inject(s, pm, references, start, seed, kinds=kinds)
        changed = grid(copy, 'Pm25')
        x = matrix(copy, changed)
        for e in labels.itertuples():
            times = pd.date_range(e.od.floor('10min'), e.do.floor('10min'), freq='10min')
            idx = pd.MultiIndex.from_product([times, [e.stanice]])
            delta = (pm[e.stanice]-changed[e.stanice]).abs().resample('10min').max()
            idx = idx[delta.reindex(times).to_numpy() > 1e-9]
            if not len(idx) or not idx.isin(x.index).all() or not idx.isin(original.index).all():
                raise ValueError(f'Nelze spárovat změnu {e.typ} (seed {seed}) s platnými původními okny.')
            pos = x.loc[idx].copy()
            pos['kind'], pos['seed'] = e.typ, seed
            rows.append(pos)
    return original, pd.concat(rows)


def fit(original, pos, *, period=TRAIN):
    data = pd.concat([original.assign(kind='background'), pos])
    # Each case has equal weight within a type. Total background weight is 12 vs 1 per type.
    weight = 1 / pos.groupby(['kind','seed']).kind.transform('size').to_numpy()
    weight /= pos.groupby('kind').seed.transform('nunique').to_numpy()
    weights = np.r_[np.full(len(original), 12 / len(original)), weight]
    model = DecisionTreeClassifier(max_depth=8, min_samples_leaf=8, random_state=42)
    model.fit(data[COLUMNS], data.kind, sample_weight=weights)
    t = model.tree_
    nodes = []
    for i in range(t.node_count):
        shares = t.value[i, 0] / t.value[i, 0].sum()
        nodes.append(dict(Feature=int(t.feature[i]), Threshold=float(t.threshold[i]),
                          Left=int(t.children_left[i]), Right=int(t.children_right[i]),
                          Kind=str(model.classes_[shares.argmax()]), Share=float(shares.max())))
    return model, dict(Version='pm25_tree_v1', Columns=COLUMNS, MinimumShare=THRESHOLD,
                       TrainingUtc=period, TrainingCases=pos.groupby(['kind','seed']).ngroups,
                       BackgroundRows=len(original), Sklearn=sklearn.__version__, Nodes=nodes)


def main(folder, out):
    out.mkdir(parents=True, exist_ok=True)
    df = load(folder)
    original, pos = build(df, TRAIN, True)
    tree, spec = fit(original, pos)
    (out/'tree.json').write_text(json.dumps(spec, indent=2, allow_nan=False), encoding='utf8')
    print('Trained', len(spec['Nodes']), 'nodes', flush=True)
    test, changed = build(df, TEST, False)
    data = pd.concat([test.assign(kind='background', seed=0), changed])
    data['proposal'] = tree.predict(data[COLUMNS])
    data['share'] = tree.predict_proba(data[COLUMNS]).max(axis=1)
    data.index.names = ['utc', 'station']
    data.to_csv(out/'evaluation.csv')
    print(data.groupby('kind').size())


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))


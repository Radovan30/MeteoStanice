"""Paired window metrics, first-hit classification and alarm runs on original station series."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_fscore_support

CODES = {'forest': 'Isolation Forest', 'tree': 'Rozhodovací strom', 'hybrid': 'Kombinace'}
STEP = pd.Timedelta('10min')


def ratio(a, b):
    return float(a / b) if b else None


def summary(original, changes, mode):
    flag = mode + '_alert'
    alarm = original[flag].astype(bool)
    # Adjacent flagged windows may only be linked within one station, never across missing data.
    previous = pd.MultiIndex.from_arrays([alarm.index.get_level_values('station'),
                                          alarm.index.get_level_values('utc') - STEP])
    runs = int((alarm.to_numpy() & ~alarm.reindex(previous, fill_value=False).to_numpy()).sum())
    days = len(original) / 144
    paired = alarm.loc[changes.index].to_numpy()
    changed = changes[flag].astype(bool).to_numpy()
    tp, fp = int(changed.sum()), int(paired.sum())
    tn, fn = len(changes)-fp, len(changes)-tp
    rows = []
    for seed, g in changes.groupby('seed'):
        g = g.sort_index()
        new = g[flag].astype(bool).to_numpy() & ~alarm.loc[g.index].to_numpy()
        hit = int(new.sum())
        first = 'miss'
        if hit:
            window = g.iloc[np.flatnonzero(new)[0]]
            first = window.proposal if mode != 'forest' and window.tree_alert else 'unknown'
        rows.append(dict(model=mode, seed=int(seed), kind=g.kind.iloc[0], windows=len(g),
                         newly_flagged=hit, coverage=hit/len(g), first=first))
    cases = pd.DataFrame(rows)
    hits = cases[cases.newly_flagged > 0]
    stats = dict(model=mode, cases=len(cases), hit=len(hits), event_recall=ratio(len(hits), len(cases)),
                 at_least_10pct=int((cases.coverage >= .1).sum()),
                 median_coverage_hits=float(hits.coverage.median()) if len(hits) else None,
                 original_windows=len(original), flagged_original=int(alarm.sum()), runs=runs,
                 observed_station_days=days, runs_per_station_day=ratio(runs, days),
                 paired_tp=tp, paired_fp=fp, paired_tn=tn, paired_fn=fn,
                 precision=ratio(tp, tp+fp), recall=ratio(tp, tp+fn), f1=ratio(2*tp, 2*tp+fp+fn),
                 accuracy=ratio(tp+tn, tp+tn+fp+fn))
    return stats, cases


def classification(cases, root, stats):
    kinds = sorted(cases.kind.unique())
    confusion = pd.crosstab(cases.kind, cases['first']).reindex(index=kinds, columns=kinds+['miss','unknown'], fill_value=0)
    confusion.to_csv(root/f"confusion_{stats['model']}.csv")
    precision, recall, f1, support = precision_recall_fscore_support(
        cases.kind, cases['first'], labels=kinds, average=None, zero_division=0)
    pd.DataFrame(dict(kind=kinds, precision=precision, recall=recall, f1=f1, cases=support)).to_csv(
        root/f"classification_{stats['model']}.csv", index=False)
    correct = int((cases.kind == cases['first']).sum())
    unknown = int((cases['first'] == 'unknown').sum())
    stats.update(first_correct=correct, first_wrong=stats['hit']-unknown-correct, unknown=unknown,
                 first_correct_per_hit=ratio(correct, stats['hit']), type_macro_f1=float(f1.mean()))


def percent(value):
    return '–' if value is None else f'{100*value:.1f} %'.replace('.', ',')


def report(data, root: Path, test):
    data = data.copy()
    data['utc'] = pd.to_datetime(data.utc, utc=True)
    keys = ['station', 'utc']
    if data[keys + ['seed', 'kind']].isna().any().any() or (data.utc != data.utc.dt.floor(STEP)).any():
        raise ValueError('Chybí identifikátor nebo čas neleží na desetiminutové mřížce.')
    if data.duplicated(['seed', *keys]).any():
        raise ValueError('Duplicitní okno stanice v jedné kopii.')
    changed = data[data.seed != 0]
    if (changed.groupby('seed').station.nunique() != 1).any():
        raise ValueError('Testovací kopie musí obsahovat změnu právě jedné stanice.')
    flags = [mode + '_alert' for mode in CODES if mode + '_alert' in data]
    if not flags or not data[flags].isin([0, 1]).all().all():
        raise ValueError('Příznaky alarmu musí obsahovat pouze 0 nebo 1.')
    if 'hybrid_alert' in flags:
        if len(flags) != 3 or not (data.hybrid_alert == (data.tree_alert.astype(bool) |
                                                         data.forest_alert.astype(bool))).all():
            raise ValueError('Hybrid musí být sjednocením alarmů stromu a Isolation Forest.')
    if 'tree_alert' in flags and ('proposal' not in data or data.loc[data.tree_alert == 1, 'proposal'].isna().any()):
        raise ValueError('U hlášení stromu chybí typ změny.')
    original = data[data.seed == 0].set_index(keys).sort_index()
    changes = data[data.seed != 0].set_index(keys)
    if original.empty or changes.empty or not original.index.is_unique or not changes.index.isin(original.index).all():
        raise ValueError('Chybí jednoznačné párování s původní řadou.')
    if (changes.groupby('seed').kind.nunique() != 1).any():
        raise ValueError('Testovací kopie musí obsahovat jediný typ změny.')
    results, cases, breakdown = [], [], []
    lines = ['# Metriky po tréninku', '', f'Test od {test[0]} do {test[1]} bez posledního okamžiku.',
             '', '| Model | Záchyt při pokrytí ≥ 10 % | Alespoň jedno nové okno | Medián pokrytí při záchytu | Úseky na původní řadě | Úseky na stanici a den |',
             '|---|---:|---:|---:|---:|---:|']
    for mode, name in CODES.items():
        if mode+'_alert' not in data:
            continue
        stats, rows = summary(original, changes, mode)
        if mode != 'forest':
            classification(rows, root, stats)
        results.append(stats)
        cases.append(rows)
        for kind, group in rows.groupby('kind'):
            hits = group[group.newly_flagged > 0]
            breakdown.append(dict(model=mode, kind=kind, cases=len(group), hits=len(hits),
                                  at_least_10pct=int((group.coverage >= .1).sum()),
                                  median_coverage_hits=hits.coverage.median(),
                                  first_correct=int((hits.kind == hits['first']).sum()) if mode != 'forest' else None))
        rate = f"{stats['runs_per_station_day']:.2f}".replace('.', ',')
        lines.append(f"| {name} | **{stats['at_least_10pct']}/{stats['cases']}** | {stats['hit']}/{stats['cases']} | "
                     f"{percent(stats['median_coverage_hits'])} | {stats['runs']} | {rate} |")
    lines.extend(['', 'Hlavním ukazatelem je záchyt s pokrytím alespoň 10 % oken. Medián se vztahuje na případy s alespoň jedním nově označeným oknem oproti původní řadě. '
                  'Pokrytí je podíl nově označených desetiminutových oken z oken se změnou. '
                  'Sousední hlášení jedné stanice tvoří úsek. Četnost vychází z počtu vyhodnocených oken děleného 144. '
                  'Bez nezávislého ověření nelze všechna hlášení na původní řadě označit za falešná.',
                  '', '## Záchyt podle typu poruchy', '',
                  '| Model | Vložená změna | Pokrytí ≥ 10 % | Nové okno | Medián pokrytí při záchytu | Správný první typ |',
                  '|---|---|---:|---:|---:|---:|'])
    names = dict(drift='Drift', spicka='Špička', posun='Posun', zamrznuti='Zamrznutí', sum='Šum', mimo_rozsah='Mimo rozsah')
    for row in breakdown:
        n = row['cases']
        median = percent(row['median_coverage_hits']) if row['hits'] else '–'
        correct = row['first_correct'] if row['first_correct'] is not None else '–'
        lines.append(f"| {CODES[row['model']]} | {names.get(row['kind'], row['kind'])} | "
                     f"{row['at_least_10pct']}/{n} | {row['hits']}/{n} | {median} | {correct} |")
    lines.extend(['', '## Rozlišení původních a upravených oken',
                  '', '| Model | Precision | Recall | F1 | Accuracy |', '|---|---:|---:|---:|---:|'])
    for s in results:
        lines.append('| '+CODES[s['model']]+' | '+' | '.join(percent(s[k]) for k in ('precision','recall','f1','accuracy'))+' |')
    lines.extend(['', f'Každé z {len(changes)} změněných oken má původní protějšek. '
                  'Zde posuzujeme obě předpovědi samostatně. Stejné původní okno se může opakovat. '
                  'Poměr tříd je 1 ku 1. Označení všech oken by tak dosáhlo F1 66,7 % za cenu hlášení i u všech původních oken. '
                  'Výsledek neodhaduje přesnost v provozu. Pomlčka znamená nedefinovanou hodnotu.'])
    for s in results:
        if 'first_correct' in s:
            lines.extend(['', '## První nově označené okno · '+CODES[s['model']], '',
                          f"Správný typ u {s['first_correct']} z {s['hit']} zachycených případů "
                          f"({percent(s['first_correct_per_hit'])}). Chybný typ u {s['first_wrong']}, neurčený u {s['unknown']}. "
                          f"Makro F1 přes typy včetně nezachycených případů činí {percent(s['type_macro_f1'])}."])
    lines.extend(['', '## Omezení', '', 'Poruchy byly simulovány na pozdějším odděleném období. '
                  'Generátor je společný s učením stromu. Kopie sdílejí podkladová data. '
                  'Počty hlášení nejsou sjednocené. Pro srovnání při stejné četnosti hlášení je třeba nastavit prahy na samostatném validačním období. Výsledky platí jen pro uvedené nastavení. '
                  'Isolation Forest sám typ neurčuje. Hodnocení nezahrnuje pravidlové kontroly aplikace.'])
    pd.DataFrame(results).to_csv(root/'metrics.csv', index=False)
    (root/'metrics.json').write_text(json.dumps(results, indent=2, allow_nan=False), encoding='utf8')
    pd.concat(cases).to_csv(root/'cases.csv', index=False)
    pd.DataFrame(breakdown).to_csv(root/'by_type.csv', index=False)
    (root/'Vysledky.md').write_text('\n'.join(lines)+'\n', encoding='utf8')
    print('\n'.join(lines[:6 + len(results)]))
    return results


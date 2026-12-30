"""Paired comparison of the deployed thresholds. No parameter tuning on the test period."""
from pathlib import Path
import sys
import pandas as pd

def compare(folder):
    # This legacy experiment writes cases.csv in a different schema than train_models.
    if (folder/'run.json').exists() or (folder/'metrics.json').exists():
        raise ValueError('Provozní srovnání vyžaduje samostatnou složku mimo výstup tréninku.')
    df = pd.read_csv(folder/'scored.csv', parse_dates=['utc'])
    if not df[['forest_alert', 'tree_alert']].isin([0, 1]).all().all():
        raise ValueError('Neplatné příznaky modelů.')
    df['hybrid_alert'] = df[['forest_alert', 'tree_alert']].max(axis=1)
    col = ['station','utc']
    original = df[df.seed == 0].set_index(col).sort_index()
    changes = df[df.seed > 0].sort_values(['seed', 'utc'])
    changed = changes.set_index(col)
    if (not original.index.is_unique or len(original) != 3*254 or changed.seed.nunique() != 120
            or df[['seed', 'station', 'utc', 'kind', 'forest_score']].isna().any().any()
            or changes.duplicated(['seed', *col]).any() or (df.seed < 0).any()
            or not changed.index.isin(original.index).all()
            or (changes.groupby('seed')[['station', 'kind']].nunique() != 1).any().any()):
        raise ValueError('Neplatné párování původních a upravených oken.')
    grid = pd.date_range('2026-12-28T07:40Z', periods=254, freq='10min')
    if not all(len(group) == 254 and group.index.get_level_values('utc').isin(grid).all()
               for _, group in original.groupby(level=0)):
        raise ValueError('Provozní srovnání vyžaduje 254 souvislých oken každé stanice.')
    results = []
    summary = []
    # Exploratory, post-hoc threshold only. Match the tree's linked alarm count on this same
    # untouched series and report separately. Never write a threshold to the deployed IF.
    def runs(a):
        return int((a & ~a.groupby(level=0).shift(1, fill_value=False)).sum())
    target = runs(original.tree_alert.astype(bool))
    for score in sorted(original.forest_score.unique(), reverse=True):
        if runs(original.forest_score > score) == target:
            original['matched_alert'] = (original.forest_score > score).astype(int)
            changed = changed.assign(matched_alert=(changed.forest_score > score).astype(int))
            (folder/'exploratory_threshold.txt').write_text(str(score), encoding='utf8')
            break
    else:
        raise ValueError('No matching alarm count')
    for model in ['forest','tree','hybrid','matched']:
        label = model+'_alert'
        alarm = original[label].astype(bool)
        # 254 consecutive intervals per station, no gaps.
        segments = int((alarm & ~alarm.groupby(level=0).shift(1, fill_value=False)).sum())
        for seed, g in changed.groupby('seed'):
            kind = g.kind.iloc[0]
            new = (g[label].values == 1) & ~alarm.loc[g.index].values
            types = g.proposal.where((g.tree_alert == 1) & (model in ('tree', 'hybrid')), 'unknown')
            n = int(new.sum())
            first = types[new].iloc[0] if n else 'miss'
            results.append([model,seed,kind,len(g),n,n/len(g),first,
                            int(((types==kind).values & new).sum())])
        summary.append([model,int(alarm.sum()),segments,segments*144/len(original)])
    cases = pd.DataFrame(results, columns=['model','seed','kind','windows','new','coverage','first','correct_windows'])
    cases.to_csv(folder/'cases.csv', index=False)
    report = []
    for name,g in cases.groupby('model'):
        for kind,s in [('all',g),*g.groupby('kind')]:
            hits = s[s.new>0]
            report.append([name,kind,len(s),len(hits),int((s.coverage>=0.1).sum()),
                           round(hits.coverage.median()*100,2) if len(hits) else None,
                           sum(hits['first']==hits.kind),sum(hits['first']=='unknown'),
                           sum((hits['first']!=hits.kind)&(hits['first']!='unknown'))])
    result = pd.DataFrame(report,columns=['model','kind','cases','hit','at_least_10pct','median_coverage_hit_pct','first_correct','unknown','first_wrong'])
    result.to_csv(folder/'detection.csv',index=False)
    baseline = pd.DataFrame(summary,columns=['model','flagged_windows','runs','runs_per_station_day'])
    baseline.to_csv(folder/'baseline.csv', index=False)
    print(result.to_string(index=False))
    print(baseline.to_string(index=False))

if __name__ == '__main__':
    compare(Path(sys.argv[1]))


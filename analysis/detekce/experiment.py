"""Spolecny beh D1-D7 na pravidelne mrizce. Konce segmentu jsou vcetne."""
from time import perf_counter

import pandas as pd

from .d1_rozsah import d1_range
from .d2_hampel import d2_hampel
from .d3_mezi_stanicemi import d3_cross
from .d4_zamrzla_hodnota import d4_flatline
from .d5_cusum import d5_cusum
from .d6_isolation_forest import d6_iforest
from .d7_vypadky import d7_gaps
from .segmenty import segments


def run(samples, pm):
    masks, times = {}, {}

    def timed(name, fn, *args):
        start = perf_counter()
        result = fn(*args)
        times[name] = perf_counter() - start
        return result

    masks["D1 rozsah"] = timed("D1", d1_range, pm)
    masks["D2 Hampel"] = timed("D2", d2_hampel, pm)
    cross, resid, scales = timed("D3", d3_cross, pm)
    masks["D3 mezi stanicemi"] = cross
    masks["D4 zamrzlá hodnota"] = timed("D4", d4_flatline, pm)
    cusum, stats = timed("D5", d5_cusum, pm)
    hourly = cusum.filter(regex="_alarm$")
    hourly.columns = pm.columns
    masks["D5 CUSUM"] = hourly.reindex(pm.index, method="ffill")
    forest = timed("D6", d6_iforest, samples, pm, resid)
    bins = forest.reset_index(names="od").pivot(index="od", columns="stanice", values="anomalie")
    masks["D6 Isolation Forest"] = bins.reindex(index=pm.index.floor("10min"), columns=pm.columns).eq(True).set_axis(pm.index)
    gaps = timed("D7", d7_gaps, samples)
    for name in ("D7 výpadek", "D7 pozdní doručení"):
        mask = pd.DataFrame(False, index=pm.index, columns=pm.columns)
        for row in gaps[gaps.metoda == name].itertuples():
            mask.loc[row.od:row.do, row.stanice] = True
        masks[name] = mask
    # Společný test až za posledním trénovacím oknem obou metod.
    cut = max(forest.index[forest.cast == "test"].min(),
              pd.Timestamp(next(iter(stats.values()))["konec_treninku_utc"], tz="UTC")).ceil("h")
    if cut >= pm.index[-1]:
        raise ValueError("Prilis kratke testovaci obdobi.")
    return masks, times, cut, resid, scales, cusum, stats, forest, gaps


def to_segments(masks, pm, gaps):
    parts = [segments(flags, pm, name) for name, flags in masks.items() if not name.startswith("D7")]
    parts.append(gaps)
    nonempty = [part for part in parts if not part.empty]
    return pd.concat(nonempty, ignore_index=True) if nonempty else parts[0]

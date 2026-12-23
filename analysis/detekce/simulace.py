"""Kontrolovany experiment: simulovane stanice s dennim profilem z exportu."""
import numpy as np
import pandas as pd

from .parametry import PARAMS


def simulate(pm, seed):
    if len(pm.columns) != 3:
        raise ValueError("Simulace vyzaduje tri stanice.")
    rng = np.random.default_rng(seed)
    # Denní profil odhadujeme jen z první poloviny reálného období.
    history = pm.iloc[:len(pm) // 2].median(axis=1)
    profile = history.groupby(history.index.hour).median().reindex(range(24)).interpolate(limit_direction="both")
    if profile.isna().any():
        raise ValueError("Chybi platne PM2.5 pro simulaci.")
    index = pd.date_range(pm.index.min().ceil("D"), periods=14 * 8640, freq="10s")
    x = np.arange(len(index)) / 360
    base = np.interp(x % 24, np.arange(24), profile.clip(1, 200), period=24)
    base *= np.exp(0.25 * np.sin(x / 8) + 0.1 * np.cos(x * 2))
    frames, labels = [], []
    faults = [("mimo_rozsah", 3), ("spicka", 2), ("zamrznuti", 90), ("posun", 360),
              ("drift", 2160), ("vypadek", 60), ("zpozdeni", 90)]
    split = max(PARAMS["cusum_trenink_podil"], PARAMS["iforest_trenink"])
    if split > 0.63:
        raise ValueError("Pro tento rozvrh musi trenink koncit pred 9. dnem.")
    for i, station in enumerate(pm.columns):
        y = np.maximum(0.1, base * (0.97 + 0.03 * i) + rng.normal(0, 0.32, len(index)))
        frame = pd.DataFrame({"StationCode": station, "MeasuredAt": index,
                              "CreatedAt": index + pd.Timedelta(seconds=2), "Sps30Status": "OK",
                              "HumidityPercent": 65 + 8 * np.cos(x / 4) + rng.normal(size=len(index)),
                              "TypicalParticleSize": rng.normal(0.54, 0.01, len(index)),
                              "Pm25_bez_poruchy": y.copy()})
        missing = np.zeros(len(index), dtype=bool)
        for j, (kind, length) in enumerate(faults):
            # Jeden zásah v každém pětihodinovém bloku napříč třemi stanicemi.
            start = (216 + 5 * (3 * j + i)) * 360 + int(rng.integers(10, 90))
            span = slice(start, start + length)
            if kind == "mimo_rozsah":
                y[span] = 1200
            elif kind == "spicka":
                y[span] += 80
            elif kind == "zamrznuti":
                y[span] = y[start]
            elif kind == "posun":
                y[span] += 25
            elif kind == "drift":
                y[span] += np.linspace(0.1, 40, length)
            elif kind == "vypadek":
                missing[span] = True
            elif kind == "zpozdeni":
                frame.loc[start:start + length - 1, "CreatedAt"] += pd.Timedelta(minutes=5)
            labels.append(dict(stanice=station, od=index[start], do=index[start + length - 1],
                               zdroj="SIMULACE", typ=kind,
                               oblast="provoz" if kind in {"vypadek", "zpozdeni"} else "senzor"))
        frame["Pm25"] = y
        frame["Pm1"] = 0.9 * y
        frames.append(frame[~missing])
    return pd.concat(frames, ignore_index=True), pd.DataFrame(labels).sort_values("od")

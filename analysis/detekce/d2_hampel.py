"""D2 Hampeluv filtr: |x - klouzavy median| > k * max(1,4826 * MAD, minimalni sum).
Okno je centrovane a liche (PARAMS["hampel_okno_vzorku"]), prah PARAMS["hampel_k"].
hampel_sensitivity() prochazi delky okna 1-30 min a k = 3, 4, 5 (citlivost na volbu okna).

Samostatne spusteni (ze slozky analysis):
  python -m detekce.d2_hampel <slozka_s_exporty> <vystup> [--from ...] [--to ...]
Popis: docs/metody/D2_hampel.md
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .parametry import PARAMS
from .segmenty import segments


def hampel(series: pd.Series, window: int, k: float) -> pd.Series:
    med = series.rolling(window, center=True, min_periods=window // 2 + 1).median()
    mad = (series - med).abs().rolling(window, center=True, min_periods=window // 2 + 1).median() * 1.4826
    floor = np.maximum(PARAMS["hampel_min_sum"], PARAMS["hampel_min_sum_rel"] * med.abs())
    scale = np.maximum(mad, floor)
    return ((series - med).abs() > k * scale) & series.notna()


def d2_hampel(pm: pd.DataFrame, window: int | None = None, k: float | None = None) -> pd.DataFrame:
    window = window or PARAMS["hampel_okno_vzorku"]
    k = k or PARAMS["hampel_k"]
    return pm.apply(lambda s: hampel(s, window, k))


def hampel_sensitivity(pm: pd.DataFrame, labels: pd.DataFrame, days: float) -> pd.DataFrame:
    # Jedna stanice muze mit i vice useku tehoz typu v jednom dni.
    references = list(labels.itertuples(index=False))
    undervoltage_count = sum(lab.typ == "podpeti_napajeni" for lab in references)
    rows = []
    for minutes in (1, 3, 5, 15, 30):
        window = 6 * minutes + 1
        for k in (3.0, 4.0, 5.0):
            seg = segments(d2_hampel(pm, window, k), pm, "Hampel")
            row = {"okno_min": minutes, "okno_vzorku": window, "k": k,
                   "segmentu_za_den_na_stanici": round(len(seg) / days / pm.shape[1], 2)}
            row["podpeti_celkem"] = undervoltage_count
            row["podpeti_zachyceno"] = 0
            for number, lab in enumerate(references, start=1):
                hit = ((seg["stanice"] == lab.stanice) & (seg["od"] <= lab.do) & (seg["do"] >= lab.od)).any()
                row[f"zachyceno_{number}_{lab.typ}_{lab.stanice}_{lab.od.isoformat()}"] = bool(hit)
                if lab.typ == "podpeti_napajeni" and hit:
                    row["podpeti_zachyceno"] += 1
            rows.append(row)
    return pd.DataFrame(rows)


from . import samostatne


def main() -> None:
    samostatne.run("D2 Hampel", lambda samples, pm: d2_hampel(pm))


if __name__ == "__main__":
    main()

"""D3 Porovnani mezi stanicemi: 1min log-pomer stanice proti medianu vsech stanic po odecteni
klouzaveho zakladu; priznak, kdyz odchylka prekroci k robustnich smerodatnych odchylek
a zaroven absolutni rozdil PARAMS["mezi_stanicemi_abs"].

Samostatne spusteni (ze slozky analysis):
  python -m detekce.d3_mezi_stanicemi <slozka_s_exporty> <vystup> [--from ...] [--to ...]
Popis: docs/metody/D3_mezi_stanicemi.md
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .parametry import PARAMS


def log_ratio(pm: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """1min mediany; log((y+1)/(c+1)) proti medianu VSECH stanic c (pri 3 stanicich odolny vuci
    odchylce jedne z nich - median dvou ostatnich by byl jejich prumer a odchylka jedne stanice by se
    prenesla do reference ostatnich). Od log-pomeru se odecte klouzavy zaklad (pomale rozdily senzoru)."""
    pm1 = pm.resample("1min").median()
    center = pm1.median(axis=1, skipna=False)
    ratios, expected = {}, {}
    for station in pm1.columns:
        r = np.log((pm1[station] + 1) / (center + 1))
        base = r.rolling(PARAMS["mezi_stanicemi_zaklad"], center=True, min_periods=30).median()
        ratios[station] = r - base
        expected[station] = (center + 1) * np.exp(base) - 1
    return pd.DataFrame(ratios), pd.DataFrame(expected)


def d3_cross(pm: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    resid, expected = log_ratio(pm)
    pm1 = pm.resample("1min").median()
    flags, scales = {}, {}
    for station in pm.columns:
        r = resid[station]
        # Stanice, ktera lezi uprostred, je casto sama medianem (r = 0) a jeji MAD vychazi 0;
        # proto dolni mez robustni skaly.
        scale = max(1.4826 * np.nanmedian(np.abs(r - np.nanmedian(r))), PARAMS["mezi_stanicemi_min_skala"])
        scales[station] = float(scale)
        flags[station] = (r.abs() > PARAMS["mezi_stanicemi_k"] * scale) & \
                         ((pm1[station] - expected[station]).abs() > PARAMS["mezi_stanicemi_abs"])
    # zpet na 10s mrizku (cela minuta)
    flags = pd.DataFrame(flags).reindex(pm.index, method="ffill").fillna(False).astype(bool)
    return flags, resid, scales


from . import samostatne


def main() -> None:
    samostatne.run("D3 mezi stanicemi", lambda samples, pm: d3_cross(pm)[0])


if __name__ == "__main__":
    main()

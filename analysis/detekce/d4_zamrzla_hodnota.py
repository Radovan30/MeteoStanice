"""D4 Zamrzla hodnota: stejna hodnota PM2,5 v PARAMS["zamrzla_vzorku"] po sobe jdoucich vzorcich.

Samostatne spusteni (ze slozky analysis):
  python -m detekce.d4_zamrzla_hodnota <slozka_s_exporty> <vystup> [--from ...] [--to ...]
Popis: docs/metody/D4_zamrzla_hodnota.md
"""
from __future__ import annotations

import pandas as pd

from .parametry import PARAMS


def d4_flatline(pm: pd.DataFrame) -> pd.DataFrame:
    n = PARAMS["zamrzla_vzorku"]
    out = {}
    for station in pm.columns:
        s = pm[station]
        same = s.diff().eq(0)
        run_id = (~same).cumsum()
        run_len = same.groupby(run_id).transform("sum") + 1
        out[station] = same.groupby(run_id).transform("any") & (run_len >= n) & s.notna()
    return pd.DataFrame(out)


from . import samostatne


def main() -> None:
    samostatne.run("D4 zamrzlá hodnota", lambda samples, pm: d4_flatline(pm))


if __name__ == "__main__":
    main()

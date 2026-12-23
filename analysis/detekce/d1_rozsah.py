"""D1 Kontrola rozsahu: hodnota PM2,5 mimo merici rozsah senzoru SPS30 (PARAMS["rozsah_pm"]).

Samostatne spusteni (ze slozky analysis):
  python -m detekce.d1_rozsah <slozka_s_exporty> <vystup> [--from ...] [--to ...]
Popis: docs/metody/D1_rozsah.md
"""
from __future__ import annotations

import pandas as pd

from .parametry import PARAMS


def d1_range(pm: pd.DataFrame) -> pd.DataFrame:
    low, high = PARAMS["rozsah_pm"]
    return (pm < low) | (pm > high)


from . import samostatne


def main() -> None:
    samostatne.run("D1 rozsah", lambda samples, pm: d1_range(pm))


if __name__ == "__main__":
    main()

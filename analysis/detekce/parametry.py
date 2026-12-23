"""Spolecne konstanty a parametry vsech detektoru.

PARAMS je jedine misto, kde se parametry meni; cely slovnik se zapisuje do vysledky.json,
takze kazdy beh je zpetne dohledatelny. Popis parametru: docs/metody/README.md.
"""
from __future__ import annotations

SAMPLE_SECONDS = 10
LOCAL_TZ = "Europe/Prague"
OK = {"OK", "None", ""}
STYLES = [("#4A90D9", "-", "o"), ("#EF8B3B", "--", "s"), ("#D2609A", ":", "^")]

PARAMS = {
    "rozsah_pm": (0.0, 1000.0),
    "hampel_okno_vzorku": 31,          # 5 min (liche, centrovane)
    "hampel_k": 4.0,                   # k = 3 dava u 10s dat mnoho jednovzorkovych spicek ze sumu (viz citlivost)
    "hampel_min_sum": 0.5,             # ug/m3: dolni mez skaly (pri cistem vzduchu je MAD ~ 0)
    "hampel_min_sum_rel": 0.05,        # nebo 5 % klouzaveho medianu
    "mezi_stanicemi_zaklad": "6h",     # klouzavy zaklad log-pomeru (pomale rozdily mezi senzory)
    "mezi_stanicemi_k": 6.0,
    "mezi_stanicemi_abs": 5.0,         # ug/m3: minimalni absolutni rozdil proti ocekavani
    "mezi_stanicemi_min_skala": 0.03,  # dolni mez robustni skaly log-pomeru (asi 3 %)
    "zamrzla_vzorku": 30,              # 5 min stejne hodnoty
    "cusum_trenink_podil": 0.5,       # chronologicky prvni polovina dat
    "cusum_k": 0.5,
    "cusum_h": 5.0,
    "iforest_podil": 0.005,
    "iforest_trenink": 0.6,
    "slouceni_segmentu_s": 60,
}

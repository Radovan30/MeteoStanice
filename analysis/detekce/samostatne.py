"""
Spolecna kostra pro samostatne spusteni jednoho detektoru:
  python -m detekce.<modul> <slozka_s_exporty> <vystup> [--from ...] [--to ...]

Nacte data stejne jako anomaly_detection.py, spusti jen vybrany detektor a ulozi
<vystup>/<metoda>_segmenty.csv; pokud jsou referencni anotace, vypise i jeho vyhodnoceni.
Vysledky jsou totozne s celkovym behem (stejne funkce, stejne parametry).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from .data import grid, load
from .hodnoceni import evaluate, relevant
from .parametry import LOCAL_TZ, PARAMS  # noqa: F401  (LOCAL_TZ pouzivaji moduly detektoru)
from .segmenty import local_times, segments


def prepare(method: str):
    parser = argparse.ArgumentParser(description=f"Samostatný běh detektoru {method}.")
    parser.add_argument("folder", type=Path, help="složka s exporty tabulek (SensorSamples*, Stations*, DeviceEvents*)")
    parser.add_argument("out", type=Path, help="výstupní složka")
    parser.add_argument("--from", dest="date_from", help="začátek období (UTC, ISO 8601)")
    parser.add_argument("--to", dest="date_to", help="konec období (UTC, bez posledního okamžiku)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    samples, _, labels = load(args.folder, args.date_from, args.date_to)
    return args, samples, labels, grid(samples, "Pm25")


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


COLUMNS = ["stanice", "metoda", "od", "do", "trvani_s", "max_hodnota"]


def finish(args, seg: pd.DataFrame, labels: pd.DataFrame, pm: pd.DataFrame, method: str) -> None:
    name = method.split()[0]
    if seg.empty:
        seg = pd.DataFrame(columns=COLUMNS)  # zadny segment: soubor jen se zahlavim
        seg.to_csv(args.out / f"{name}_segmenty.csv", index=False)
    else:
        local_times(seg).round(3).to_csv(args.out / f"{name}_segmenty.csv", index=False)
    days = (pm.index.max() - pm.index.min()).total_seconds() / 86400
    labels = relevant(labels, method)
    methods = ["D7 výpadek", "D7 pozdní doručení"] if name == "D7" else [method]
    evaluation = evaluate(seg, labels, days, methods)
    write_json(args.out / f"{name}.json", {"parametry": PARAMS, "obdobi_dni": round(days, 2),
                                           "segmentu": len(seg), "referencni_anomalie": len(labels),
                                           "hodnoceni": evaluation.to_dict("records")})
    print(evaluation.to_string(index=False) if len(evaluation) else f"{method}: žádný segment")
    print(f"Hotovo: {args.out}")


def run(method: str, detect) -> None:
    """detect(samples, pm) -> tabulka priznaku cas x stanice (bool) na 10s mrizce."""
    args, samples, labels, pm = prepare(method)
    finish(args, segments(detect(samples, pm), pm, method), labels, pm, method)

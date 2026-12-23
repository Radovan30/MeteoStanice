#!/usr/bin/env python3
"""Semisynteticky experiment: poruchy vlozene do kopie realnych dat, opakovane pro vice seedu.

Pouziti (ze slozky analysis):
  python semisyntetika.py "C:\\cesta\\data_20.12.2026" vysledky_semisynteza --from 2026-11-18T19:40:00 --seeds 20

Vystup (vse oznaceno jako SEMISYNTEZA):
  Tabulky/poruchy.csv            vsechny vlozene poruchy (seed, stanice, typ, cas UTC, velikost)
  Tabulky/kontrola_vlozeni.csv   kontrola, ze data obsahuji presne vlozene zmeny
  Tabulky/zasahy.csv             kazda porucha x metoda: zachyceno (jen NOVE alarmy proti behu bez poruch), posun, pokryti
  Tabulky/zasahy_prekryv.csv     totez, ale pocita i alarmy, ktere byly v datech uz bez poruchy (nahodny prekryv)
  Tabulky/souhrn_typy.csv        recall podle metody a typu (pooled, 95% Wilsonuv interval, rozpeti pres seedy)
  Tabulky/cusum_drift.csv        D5: novy alarm behem driftu
  Tabulky/zakladni_beh.csv       alarmy bez vlozenych poruch v testu (horni odhad falesnych alarmu)
  vysledky.json                  parametry, seedy, hranice testu
Zachyceni = metoda oznacila v useku poruchy aspon jeden bod, ktery v behu BEZ vlozenych poruch oznaceny nebyl.
Bez tohoto rozliseni by metody s castymi alarmy (D2) "zachytily" dlouhe poruchy nahodou.
Detekce bezi offline (centrovana okna); posun neni reakcni doba online systemu.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from detekce.d5_cusum import drift_onsets
from detekce.data import grid, load
from detekce.experiment import run
from detekce.hodnoceni import score
from detekce.parametry import PARAMS
from detekce.semisynteza import TYPY, inject, verify


def wilson(k, n, z=1.96):
    if n == 0:
        return np.nan, np.nan
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half) + 0.0, min(1.0, centre + half)  # + 0.0 odstrani zapornou nulu


def test_masks(masks, cut):
    return {name: flags.loc[cut:] for name, flags in masks.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--from", dest="date_from")
    parser.add_argument("--to", dest="date_to")
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--first-seed", type=int, default=1)
    args = parser.parse_args()
    (args.out / "Tabulky").mkdir(parents=True, exist_ok=True)

    samples, _, real_labels = load(args.folder, args.date_from, args.date_to)
    pm = grid(samples, "Pm25")
    masks, _, cut, *_ = run(samples, pm)
    base_test = test_masks(masks, cut)
    # Zakladni beh bez vlozenych poruch: alarmy v testu mimo zname udalosti = horni odhad falesnych alarmu.
    base = score(test_masks(masks, cut), real_labels[real_labels["do"] >= cut].assign(od=lambda d: d.od.clip(lower=cut)), False)
    base["souhrn"].to_csv(args.out / "Tabulky" / "zakladni_beh.csv", index=False, encoding="utf-8-sig")

    all_labels, checks, hits, overlaps, drifts = [], [], [], [], []
    for seed in range(args.first_seed, args.first_seed + args.seeds):
        injected, labels = inject(samples, pm, real_labels, cut, seed)
        check = verify(samples, injected, labels).assign(seed=seed)
        checks.append(check)
        pm_i = grid(injected, "Pm25")
        masks_i, _, cut_i, _, _, cusum_i, _, _, _ = run(injected, pm_i)
        if cut_i != cut:
            raise RuntimeError(f"Hranice testu se zmenila (seed {seed}): {cut_i} != {cut}")
        injected_test = test_masks(masks_i, cut)
        new_flags = {name: flags & ~base_test[name].reindex(index=flags.index, columns=flags.columns).fillna(False).astype(bool)
                     for name, flags in injected_test.items()}
        hits.append(score(new_flags, labels, False)["zasahy"].assign(seed=seed))
        overlaps.append(score(injected_test, labels, False)["zasahy"].assign(seed=seed))
        drifts.append(drift_onsets(cusum_i, labels).assign(seed=seed))
        all_labels.append(labels)
        print(f"seed {seed}: vlozeno {len(labels)}, kontrola ok {int(check.ok.sum())}/{len(check)}, "
              f"okoli beze zmeny {int(check.okoli_beze_zmeny.sum())}/{len(check)}", flush=True)

    labels = pd.concat(all_labels, ignore_index=True)

    def prepare(frames):
        frame = pd.concat(frames, ignore_index=True).merge(
            labels[["seed", "stanice", "od", "typ", "velikost", "uroven_stanice", "trvani_s"]],
            on=["seed", "stanice", "od", "typ"], how="left")
        # D7 jako celek: vypadek NEBO pozdni doruceni
        d7 = frame[frame.metoda.str.startswith("D7")].groupby(["seed", "stanice", "typ", "od", "do"], as_index=False).agg(
            zachyceno=("zachyceno", "max"), posun_s=("posun_s", "min"), pokryti=("pokryti", "max"))
        return pd.concat([frame, d7.assign(metoda="D7 celkem")], ignore_index=True)

    hits, overlaps = prepare(hits), prepare(overlaps)
    raw = overlaps.groupby(["metoda", "typ"]).zachyceno.mean().rename("recall_prekryv")
    rows = []
    for (method, kind), g in hits.groupby(["metoda", "typ"]):
        k, n = int(g.zachyceno.sum()), len(g)
        lo, hi = wilson(k, n)
        per_seed = g.groupby("seed").zachyceno.mean()
        rows.append(dict(metoda=method, typ=kind, oblast=TYPY[kind], poruch=n, zachyceno=k, recall=k / n,
                         ci95_dolni=lo, ci95_horni=hi, median_posunu_s=g.loc[g.zachyceno == 1, "posun_s"].median(),
                         prumer_pokryti=g.pokryti.mean(), seedu=per_seed.size))
    summary = pd.DataFrame(rows).merge(raw.reset_index(), on=["metoda", "typ"], how="left")
    labels.to_csv(args.out / "Tabulky" / "poruchy.csv", index=False, encoding="utf-8-sig")
    pd.concat(checks, ignore_index=True).to_csv(args.out / "Tabulky" / "kontrola_vlozeni.csv", index=False, encoding="utf-8-sig")
    hits.to_csv(args.out / "Tabulky" / "zasahy.csv", index=False, encoding="utf-8-sig")
    overlaps.to_csv(args.out / "Tabulky" / "zasahy_prekryv.csv", index=False, encoding="utf-8-sig")
    summary.round(4).to_csv(args.out / "Tabulky" / "souhrn_typy.csv", index=False, encoding="utf-8-sig")
    pd.concat(drifts, ignore_index=True).to_csv(args.out / "Tabulky" / "cusum_drift.csv", index=False, encoding="utf-8-sig")
    (args.out / "vysledky.json").write_text(json.dumps({
        "semisynteza": True, "seedy": list(range(args.first_seed, args.first_seed + args.seeds)),
        "test_od_utc": str(cut), "test_do_utc": str(pm.index[-1]), "typy": TYPY, "parametry": PARAMS,
        "poruch": len(labels)}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    pivot = summary.pivot(index="typ", columns="metoda", values="recall").round(2)
    print(pivot.to_string())
    print(f"Hotovo: {args.out}")


if __name__ == "__main__":
    main()

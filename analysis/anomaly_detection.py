#!/usr/bin/env python3
"""
Detekce anomalii v surovych 10s vzorcich (SensorSamples) a vyhodnoceni detektoru.

Vstup:  slozka s exporty tabulek PostgreSQL (SensorSamples*, Stations*, DeviceEvents*,
        volitelne StationAnnotations* pro referencni anotace).
Vystup: tabulky (CSV), grafy (SVG + PNG 300 dpi), vysledky.json.

Jednotlive metody jsou v balicku detekce/ (kazda ve vlastnim modulu, lze je spustit i samostatne:
  python -m detekce.d2_hampel ...); dokumentace metod je v docs/metody/.

Detektory (PM2,5, kazda stanice zvlast; parametry v PARAMS):
  D1 rozsah        hodnota mimo merici rozsah senzoru (PM 0-1000 ug/m3, RH 0-100 %, ...)
  D2 Hampel        |x - klouzavy median| > k * max(1,4826*MAD, minimalni sum); okno centrovane, liche
  D3 mezi stanicemi  (1min mediany) log-pomer stanice proti medianu vsech stanic se odchyli od sveho klouzaveho
                   zakladu o vic nez k robustnich smerodatnych odchylek a zaroven o vic nez dany
                   absolutni rozdil (lokalni nebo technicka anomalie jedne stanice)
  D4 zamrzla hodnota  stejna hodnota N po sobe jdoucich vzorku
  D5 CUSUM         oboustranny CUSUM hodinovych medianu log-pomeru proti ostatnim po odecteni
                   vztahu na koncentraci z treninkove poloviny dat (drift, zmena urovne jedne stanice)
  D6 Isolation Forest  10min priznaky (uroven, rozdil od ostatnich, variabilita, RH, pomer PM1/PM2,5,
                   typicka velikost); uceni jen na chronologicky prvni casti dat
  D7 vypadky a zpozdeni  mezera ve 10s mrizce > 60 s, doruceni pozdeji nez 60 s

Klasifikace segmentu D2: soucasne u >= 2 stanic a bez priznaku D3 => "spolecna udalost"
(pravdepodobne skutecna zmena ovzdusi); jen u jedne stanice nebo s priznakem D3 => "lokalni/technicka".
Detekovana odlehla hodnota neni automaticky chybne mereni.

Referencni anotace (pro precision, recall, zpozdeni detekce):
  - StationAnnotations s IsAnomaly, rozlisene podle oblasti,
  - podpeti odvozene ze SensorSamples.BatteryVoltage.
Bez anotaci se metriky presnosti nepocitaji; vypise se jen pocet a shoda detekci.

Pouziti:
  python anomaly_detection.py "C:\\...\\Databaze_csv" vysledky_detekce --from 2026-11-18T19:40:00
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from detekce.d1_rozsah import d1_range
from detekce.d2_hampel import d2_hampel, hampel, hampel_sensitivity  # noqa: F401
from detekce.d3_mezi_stanicemi import d3_cross, log_ratio  # noqa: F401
from detekce.d4_zamrzla_hodnota import d4_flatline
from detekce.d5_cusum import drift_onsets
from detekce.d6_isolation_forest import d6_iforest, iforest_segments
from detekce.d7_vypadky import d7_gaps
from detekce.data import grid, load, reference_labels  # noqa: F401
from detekce.grafy import plot_cross, plot_cusum, plot_iforest, plot_methods, plot_zoom, save  # noqa: F401
from detekce.hodnoceni import evaluate, score, relevant
from detekce.experiment import run, to_segments
from detekce.simulace import simulate
from detekce.parametry import LOCAL_TZ, OK, PARAMS, SAMPLE_SECONDS, STYLES  # noqa: F401
from detekce.segmenty import classify, episodes, local_times, segments


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--from", dest="date_from")
    parser.add_argument("--to", dest="date_to")
    parser.add_argument("--simulate", action="store_true", help="Samostatny kontrolovany experiment")
    parser.add_argument("--seed", type=int, default=20261220)
    args = parser.parse_args()
    if args.simulate:
        args.out = args.out / f"SIMULACE_{args.seed}"
    for sub in ("Tabulky", "Grafy"):
        (args.out / sub).mkdir(parents=True, exist_ok=True)

    samples, events, labels = load(args.folder, args.date_from, args.date_to)
    pm = grid(samples, "Pm25")
    if args.simulate:
        samples, labels = simulate(pm, args.seed)
        samples.to_csv(args.out / "SIMULACE_vzorky.csv.gz", index=False)
        pm = grid(samples, "Pm25")
    days = len(pm) * SAMPLE_SECONDS / 86400
    masks, times, cut, resid, scales, cusum, cusum_stats, iforest, gaps = run(samples, pm)
    cross = masks["D3 mezi stanicemi"]
    seg = to_segments(masks, pm, gaps).sort_values(["od", "stanice"])
    test = {name: flags.loc[cut:] for name, flags in masks.items()}
    refs = labels[labels["do"] >= cut].copy() if len(labels) else labels
    if len(refs):
        refs["od"] = refs.od.clip(lower=cut)
    tables = score(test, refs, args.simulate)
    if args.simulate:
        tables["cusum_drift"] = drift_onsets(cusum, refs)
    for name, table in tables.items():
        table.to_csv(args.out / "Tabulky" / f"test_{name}.csv", index=False)
    pd.Series(times, name="sekundy").to_csv(args.out / "Tabulky" / "cas.csv", index_label="metoda")

    classified = classify(seg, cross)
    sensor_labels = relevant(labels, "D1")
    episode_table = episodes(seg, sensor_labels)
    evaluation = evaluate(seg, labels, days, masks)
    sensitivity = hampel_sensitivity(pm, sensor_labels, days)

    fmt = local_times
    fmt(seg).round(3).to_csv(args.out / "Tabulky" / "detekce_segmenty.csv", index=False)
    fmt(classified).round(3).to_csv(args.out / "Tabulky" / "hampel_klasifikace.csv", index=False)
    evaluation.to_csv(args.out / "Tabulky" / "hodnoceni_metod.csv", index=False)
    fmt(episode_table).to_csv(args.out / "Tabulky" / "epizody.csv", index=False)
    sensitivity.to_csv(args.out / "Tabulky" / "citlivost_hampel.csv", index=False)
    fmt(labels).to_csv(args.out / "Tabulky" / "referencni_anomalie.csv", index=False)
    iforest.assign(cas=iforest.index.tz_convert(LOCAL_TZ).strftime("%Y-%m-%d %H:%M")).round(4).to_csv(
        args.out / "Tabulky" / "isolation_forest_10min.csv", index=False)
    cusum.round(3).to_csv(args.out / "Tabulky" / "cusum_hodinove.csv")
    pd.DataFrame.from_dict(cusum_stats, orient="index").to_csv(
        args.out / "Tabulky" / "cusum_alarmy.csv", index_label="stanice")
    iforest.groupby(["stanice", "cast"]).anomalie.agg(["size", "sum"]).to_csv(
        args.out / "Tabulky" / "iforest_intervaly.csv")

    if not args.simulate:
        plot_zoom(pm, seg, "2026-11-19T06:30", "2026-11-19T07:15",
              "Technická anomálie: podpětí napájení stanice 001 (19. 11.)", "01_podpeti_19-11", args.out, log=True)
        plot_zoom(pm, seg, "2026-11-30T16:20", "2026-11-30T18:10",
              "Společná událost všech stanic (30. 11.)", "02_spolecna_udalost_30-11", args.out)
        plot_zoom(pm, seg, "2026-12-02T18:30", "2026-12-02T22:30",
              "Opakované krátké odchylky jen u stanice 002 (2. 12.)", "07_odchylky_002_2-12", args.out)
    plot_cross(resid, scales, args.out)
    plot_cusum(cusum, args.out)
    plot_methods(evaluation, args.out)
    plot_iforest(iforest, args.out)

    result = {"parametry": PARAMS, "obdobi_dni": round(days, 2), "robustni_rozptyl_logpomeru": scales,
              "simulace": args.simulate, "seed": args.seed if args.simulate else None,
              "test_od_utc": str(cut), "test_do_vcetne_utc": str(pm.index[-1]), "cas_s": times,
              "cusum": cusum_stats, "hodnoceni": json.loads(evaluation.to_json(orient="records")),
              "klasifikace_hampel": classified["klasifikace"].value_counts().to_dict(),
              "epizody": episode_table["klasifikace"].value_counts().to_dict() if len(episode_table) else {},
              "referencni_anomalie": len(labels)}
    (args.out / "vysledky.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(evaluation.to_string(index=False))
    print(f"Hotovo: {args.out}")


if __name__ == "__main__":
    main()

"""Udalostni vyhodnoceni detektoru proti referencnim anotacim (recall, podil segmentu na znamych
anomaliich, median zpozdeni detekce, pocet segmentu za den).

Popis: docs/metody/hodnoceni.md
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .parametry import SAMPLE_SECONDS


def relevant(labels, method):
    if "oblast" not in labels:
        return labels
    return labels[labels.oblast == ("provoz" if method.startswith("D7") else "senzor")]


def evaluate(seg: pd.DataFrame, references: pd.DataFrame, days: float, methods=None) -> pd.DataFrame:
    """Udalostni hodnoceni: detekovana referencni anomalie = prekryv s alespon jednim segmentem metody.
    Precision = podil segmentu, ktere se prekryvaji s referencni anomalii (jen pokud jsou anotace)."""
    rows = []
    for method in (methods if methods is not None else seg.metoda.unique()):
        if method.startswith("D5"):
            continue
        labels = relevant(references, method)
        part = seg[seg.metoda == method]
        tp_labels, delays = 0, []
        for _, lab in labels.iterrows():
            hit = part[(part["stanice"] == lab["stanice"]) & (part["od"] <= lab["do"]) & (part["do"] >= lab["od"])]
            if len(hit):
                tp_labels += 1
                delays.append(max(0.0, (hit["od"].min() - lab["od"]).total_seconds()))
        matched = 0
        if len(labels):
            for _, s in part.iterrows():
                lab = labels[(labels["stanice"] == s["stanice"]) & (labels["od"] <= s["do"]) & (labels["do"] >= s["od"])]
                matched += int(len(lab) > 0)
        row = {"metoda": method, "segmentu": len(part), "segmentu_za_den": round(len(part) / days, 2),
               "z_toho_jeden_vzorek": int((part["trvani_s"] <= SAMPLE_SECONDS).sum()),
               "referencnich_anomalii": len(labels)}
        if len(labels):
            recall = tp_labels / len(labels)
            precision = matched / len(part) if len(part) else np.nan
            row.update({"zachyceno": tp_labels, "recall": round(recall, 3),
                        # Jen orientacne: bez uplnych anotaci nejde odlisit falesny poplach od nezapsane skutecne udalosti.
                        "podil_segmentu_na_znamych": round(precision, 3),
                        "zpozdeni_detekce_s_median": float(np.median(delays)) if delays else np.nan})
        rows.append(row)
    return pd.DataFrame(rows)


def ratios(tp, fp, fn):
    def divide(a, b):
        return a / b if b else np.nan
    return dict(precision=divide(tp, tp + fp), recall=divide(tp, tp + fn),
                f1=divide(2 * tp, 2 * tp + fp + fn))


def score(masks, references, complete):
    """Body pred sloucenim. Alarm = souvisly beh kladnych bodu jedne stanice."""
    stations, types, totals, targets = [], [], [], []
    for method, flags in masks.items():
        if method.startswith("D5"):
            continue
        labels = relevant(references, method)
        days = len(flags) * SAMPLE_SECONDS / 86400
        rows = []
        for station, series in flags.items():
            pred = series.to_numpy(dtype=bool)
            truth = np.zeros(len(pred), dtype=bool)
            # Faults from the other domain are not normal operation.
            eligible = np.ones(len(pred), dtype=bool)
            for other in references[references.stanice == station].itertuples():
                eligible[series.index.slice_indexer(other.od, other.do)] = False
            refs = labels[labels.stanice == station]
            delays = []
            for lab in refs.itertuples():
                sl = series.index.slice_indexer(lab.od, lab.do)
                truth[sl] = True
                hits = np.flatnonzero(pred[sl])
                delay = (series.index[sl][hits[0]] - lab.od).total_seconds() if len(hits) else np.nan
                if len(hits):
                    delays.append(delay)
                types.append(dict(metoda=method, stanice=station, typ=lab.typ, od=lab.od, do=lab.do,
                                  zachyceno=int(bool(len(hits))), posun_s=delay,
                                  body=len(pred[sl]), zasazene_body=len(hits),
                                  pokryti=pred[sl].mean() if len(pred[sl]) else np.nan))
            edges = np.flatnonzero(np.diff(np.r_[False, pred, False])).reshape(-1, 2)
            eligible |= truth
            unmatched = sum(eligible[a:b].all() and not truth[a:b].any() for a, b in edges)
            row = dict(metoda=method, stanice=station, alarmy=len(edges), nezname=unmatched,
                       udalosti=len(refs), zachyceno=len(delays),
                       udalostni_recall=len(delays) / len(refs) if len(refs) else np.nan,
                       median_posunu_s=np.median(delays) if delays else np.nan)
            if complete:
                tp, fp, fn = int((pred & truth).sum()), int((pred & ~truth & eligible).sum()), int((~pred & truth).sum())
                row.update(tp=tp, fp=fp, fn=fn, tn=int(eligible.sum())-tp-fp-fn,
                           falesne_za_den=unmatched / days, **ratios(tp, fp, fn))
            else:
                row["neoverene_za_den"] = unmatched / days
            rows.append(row)
        stations.extend(rows)
        frame = pd.DataFrame(rows)
        n = frame.udalosti.sum()
        total = dict(metoda=method, udalosti=n, zachyceno=frame.zachyceno.sum(),
                     udalostni_recall=frame.zachyceno.sum()/n if n else np.nan,
                     alarmy=frame.alarmy.sum(), dnu_na_stanici=days)
        if complete:
            micro = ratios(frame.tp.sum(), frame.fp.sum(), frame.fn.sum())
            # One fault vs normal: other labelled faults are excluded, not false positives.
            events = pd.DataFrame([r for r in types if r["metoda"] == method])
            if len(events):
                for kind, group in events.groupby("typ"):
                    tp = group.zasazene_body.sum()
                    fn = group.body.sum() - tp
                    fp = frame.fp.sum()
                    targets.append(dict(metoda=method, typ=kind, udalosti=len(group),
                                        zachyceno=group.zachyceno.sum(), tp=tp, fp=fp, fn=fn,
                                        **ratios(tp, fp, fn)))
            for key, value in micro.items():
                total["mikro_" + key] = value
                total["makro_" + key] = frame[key].mean()
                total["n_" + key] = frame[key].count()
            total["falesne_na_stanici_za_den"] = frame.falesne_za_den.mean()
        else:
            total["neoverene_na_stanici_za_den"] = frame.neoverene_za_den.mean()
        totals.append(total)
    detail = pd.DataFrame(types, columns=["metoda","stanice","typ","od","do","zachyceno","posun_s","pokryti"])
    grouped = detail.groupby(["metoda","typ"], as_index=False).agg(
        udalosti=("typ","size"), zachyceno=("zachyceno","sum"), udalostni_recall=("zachyceno","mean"),
        median_posunu_s=("posun_s","median"), prumer_pokryti=("pokryti","mean"))
    tables = {"souhrn": pd.DataFrame(totals), "stanice": pd.DataFrame(stations), "typy": grouped, "zasahy": detail}
    if targets:
        tables["typ_proti_normalu"] = pd.DataFrame(targets)
    return tables

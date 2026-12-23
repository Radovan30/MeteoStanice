"""Ulozeny model D6 (Isolation Forest): uceni, export do ONNX a joblib, metadata a pouziti nad exportem.

Model se uci se stejnymi priznaky a parametry jako D6 (detekce.d6_isolation_forest.features, new_model).
Konvence skore jako v D6: skore = -score_samples(x); interval je anomalie, kdyz skore > prah,
kde prah = -offset_ (offset_ nastavi scikit-learn z podilu PARAMS["iforest_podil"] na trenovacich datech).

Dve verze:
  hodnotici  - uci se do hranice z diplomove prace (prvnich 60 % obdobi bez 3 h odstupu), test od 8. 12.
  provozni   - uci se na celem obdobi bez referencnich anomalii a jejich okoli +-6 h.

Vystup slozky modelu:
  model.onnx       - model pro onnxruntime (C#: Microsoft.ML.OnnxRuntime); vstup float32 [N, 6] v poradi FEATURES,
                     vystupy "label" (1 normalni, -1 anomalie) a "scores" (= decision_function = score_samples - offset_)
  model.joblib     - tentyz model pro Python (scikit-learn)
  model_meta.json  - priznaky a jejich definice, prah, obdobi uceni, verze knihoven

Pouziti ulozeneho modelu nad exportem (ze slozky analysis):
  python -m detekce.model_export skore <slozka_modelu> <slozka_s_exporty> <vystup.csv> [--from ...] [--to ...]
Uceni a ulozeni obou verzi:
  python -m detekce.model_export uceni <slozka_s_exporty> <cilova_slozka> [--from ...] [--to ...]
"""
from __future__ import annotations

import argparse
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .d6_isolation_forest import FEATURES, features, new_model, partition
from .parametry import PARAMS

MODEL_VERSION = "iforest_v1"
OKOLI_ANOMALII = pd.Timedelta("6h")

FEATURE_DEFS = {
    "log_pm25": "ln(1 + prumer PM2,5 [ug/m3] z 10s vzorku v 10min intervalu)",
    "rozdil_od_ostatnich": "prumer 1min reziduii log-pomeru stanice k medianu stanic po odecteni klouzaveho "
                           "zakladu (D3, okno PARAMS['mezi_stanicemi_zaklad']) v 10min intervalu",
    "variabilita": "ln(1 + smerodatna odchylka PM2,5 [ug/m3] z 10s vzorku v 10min intervalu)",
    "rh": "prumerna relativni vlhkost [%] v 10min intervalu",
    "pm1_pm25": "median pomeru PM1/PM2,5 v 10min intervalu (jen vzorky s PM2,5 > 0,5 ug/m3)",
    "velikost": "median typicke velikosti castic SPS30 [um] v 10min intervalu",
}


def operational_mask(data: pd.DataFrame, labels: pd.DataFrame) -> np.ndarray:
    """True pro intervaly bez referencni anomalie (vsech oblasti) a mimo jejich okoli +-6 h."""
    keep = np.ones(len(data), dtype=bool)
    start = data.index
    for row in labels.itertuples():
        hit = (start + pd.Timedelta("10min") > row.od - OKOLI_ANOMALII) & (start < row.do + OKOLI_ANOMALII)
        if "vse" not in str(getattr(row, "stanice", "")):
            hit &= (data["stanice"].values == row.stanice)
        keep &= ~np.asarray(hit)
    return keep


def fit(X: pd.DataFrame):
    model = new_model()
    model.fit(X[FEATURES])
    return model


def skore(model, X: pd.DataFrame) -> np.ndarray:
    return -model.score_samples(X[FEATURES])


def to_onnx(model):
    from skl2onnx import convert_sklearn
    from skl2onnx.common.data_types import FloatTensorType
    return convert_sklearn(model, initial_types=[("priznaky", FloatTensorType([None, len(FEATURES)]))],
                           target_opset={"": 17, "ai.onnx.ml": 3})


def onnx_skore(onnx_bytes: bytes, X: pd.DataFrame, offset: float) -> tuple[np.ndarray, np.ndarray]:
    import onnxruntime as ort
    sess = ort.InferenceSession(onnx_bytes, providers=["CPUExecutionProvider"])
    label, scores = sess.run(None, {"priznaky": X[FEATURES].to_numpy(np.float32)})
    return -(scores.ravel() + offset), label.ravel()


def save(model, folder: Path, variant: str, data: pd.DataFrame, train: np.ndarray, extra: dict) -> dict:
    import joblib, onnx, sklearn, skl2onnx
    folder.mkdir(parents=True, exist_ok=True)
    onx = to_onnx(model)
    (folder / "model.onnx").write_bytes(onx.SerializeToString())
    joblib.dump(model, folder / "model.joblib")
    tr = data[train]
    meta = {
        "model": MODEL_VERSION, "varianta": variant, "vytvoreno_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "metoda": "IsolationForest (scikit-learn), uceni bez ucitele",
        "priznaky": FEATURES, "definice_priznaku": FEATURE_DEFS, "interval": "10min, zarovnano na UTC, levy okraj",
        "skore": "skore = -score_samples(x); vyssi = neobvyklejsi",
        "prah_skore": float(-model.offset_), "onnx_offset": float(model.offset_),
        "onnx_vystupy": {"label": "1 normalni / -1 anomalie", "scores": "decision_function = score_samples - offset_"},
        "prevod_onnx_na_skore": "skore = -(scores + onnx_offset)",
        "parametry": {"n_estimators": model.n_estimators, "contamination": PARAMS["iforest_podil"],
                      "random_state": model.random_state, "max_samples": int(model.max_samples_),
                      "mezi_stanicemi_zaklad": PARAMS["mezi_stanicemi_zaklad"]},
        "uceni": {"od_utc": str(tr.index.min()), "do_utc": str(tr.index.max() + pd.Timedelta("10min")),
                  "intervalu": int(train.sum()), "podle_stanic": tr["stanice"].value_counts().sort_index().to_dict()},
        "verze": {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                  "skl2onnx": skl2onnx.__version__, "onnx": onnx.__version__},
    }
    meta.update(extra)
    (folder / "model_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def train_both(samples, pm, resid, labels, out: Path) -> dict:
    data = features(samples, pm, resid)
    data["cast"] = partition(data.index)
    res = {}
    tr_eval = (data["cast"] == "trenink").to_numpy()
    m_eval = fit(data[tr_eval])
    res["hodnotici"] = (m_eval, tr_eval)
    tr_op = operational_mask(data, labels)
    m_op = fit(data[tr_op])
    res["provozni"] = (m_op, tr_op)
    for name, (m, tr) in res.items():
        save(m, out / name, name, data, tr, {"referencnich_anomalii_vynechano": int(len(labels)) if name == "provozni" else 0})
    return data, res


def main() -> None:
    from .d3_mezi_stanicemi import d3_cross
    from .data import grid, load
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("uceni"); a.add_argument("folder", type=Path); a.add_argument("out", type=Path)
    b = sub.add_parser("skore"); b.add_argument("model", type=Path); b.add_argument("folder", type=Path); b.add_argument("out", type=Path)
    for p in (a, b):
        p.add_argument("--from", dest="date_from"); p.add_argument("--to", dest="date_to")
    args = ap.parse_args()
    samples, _events, labels = load(args.folder, args.date_from, args.date_to)
    pm = grid(samples, "Pm25")
    _cross, resid, _scales = d3_cross(pm)
    if args.cmd == "uceni":
        train_both(samples, pm, resid, labels, args.out)
        print(f"Ulozeno: {args.out}")
        return
    import onnxruntime  # noqa: F401  (kontrola dostupnosti)
    meta = json.loads((args.model / "model_meta.json").read_text(encoding="utf-8"))
    data = features(samples, pm, resid)
    s, label = onnx_skore((args.model / "model.onnx").read_bytes(), data, meta["onnx_offset"])
    out = data.assign(skore=s, anomalie=label == -1, model=meta["model"] + "/" + meta["varianta"])
    out.reset_index(names="od_utc").round(5).to_csv(args.out, index=False)
    print(f"{int(out.anomalie.sum())} z {len(out)} intervalu nad prahem {meta['prah_skore']:.4f}; ulozeno {args.out}")


if __name__ == "__main__":
    main()

"""Uceni, export a vyhodnoceni ulozeneho modelu D6 (Isolation Forest).

Ze slozky analysis:
  python model_vyhodnoceni.py "C:\\cesta\\data_20.12.2026" model vysledky_20261222_model --from 2026-11-18T19:40:00

Vytvori model/hodnotici a model/provozni (ONNX, joblib, model_meta.json), overi shodu ONNX se scikit-learn
a do vystupni slozky ulozi tabulky (Tabulky/) a grafy (Grafy/): rozdeleni skore, prah vs. alarmy a zachyceni
semisyntetickych poruch (seedy 1-20, stejne jako semisyntetika.py), stabilitu a permutacni vliv priznaku.
Popis vysledku: <vystup>/REPORT.md, metoda: docs/metody/D6_model.md
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import IsolationForest

from detekce import model_export as me
from detekce.d3_mezi_stanicemi import d3_cross
from detekce.d6_isolation_forest import FEATURES, features
from detekce.data import grid, load
from detekce.parametry import PARAMS
from detekce.semisynteza import inject

TEST_OD = pd.Timestamp("2026-12-07T23:00:00Z")   # spolecna testovaci cast z diplomove prace (experiment.run)
SENZ = ["mimo_rozsah", "spicka", "zamrznuti", "posun", "drift", "sum"]


def caught(df, t):
    new = (df.skore_s > t) & ~(df.skore_bez > t)
    return new.groupby(df.porucha).any()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path); ap.add_argument("model", type=Path); ap.add_argument("out", type=Path)
    ap.add_argument("--from", dest="date_from"); ap.add_argument("--to", dest="date_to")
    args = ap.parse_args()
    (args.out / "Tabulky").mkdir(parents=True, exist_ok=True); (args.out / "Grafy").mkdir(exist_ok=True)

    samples, _, labels = load(args.folder, args.date_from, args.date_to)
    pm = grid(samples, "Pm25")
    _, resid, _ = d3_cross(pm)
    data, res = me.train_both(samples, pm, resid, labels, args.model)
    m, tr = res["hodnotici"]
    thr = -m.offset_
    data["skore_h"] = me.skore(m, data)
    for name, (mm, _) in res.items():
        s_ox, lab_ox = me.onnx_skore((args.model / name / "model.onnx").read_bytes(), data, float(mm.offset_))
        s_py = me.skore(mm, data)
        print(f"{name}: ONNX max|rozdil| {np.abs(s_py - s_ox).max():.2e}, neshod {int(((s_py > -mm.offset_) != (lab_ox == -1)).sum())}")

    # semisynteticke poruchy (stejne seedy jako semisyntetika.py), skore po intervalech
    base = data.reset_index(names="od_i").set_index(["stanice", "od_i"])["skore_h"]
    rows = []
    for seed in range(1, 21):
        inj, fl = inject(samples, pm, labels, TEST_OD, seed)
        pm_i = grid(inj, "Pm25"); _, resid_i, _ = d3_cross(pm_i)
        f_i = features(inj, pm_i, resid_i); f_i["skore_h"] = me.skore(m, f_i)
        for row in fl[fl.typ.isin(SENZ)].itertuples():
            w = f_i[(f_i.stanice == row.stanice) & (f_i.index + pd.Timedelta("10min") > row.od) & (f_i.index <= row.do)]
            b = base.reindex(list(zip([row.stanice] * len(w), w.index))).to_numpy()
            rows += [dict(seed=seed, typ=row.typ, porucha=f"{seed}_{row.typ}", skore_s=s, skore_bez=bb)
                     for s, bb in zip(w.skore_h.to_numpy(), b)]
    semi = pd.DataFrame(rows); typ_of = semi.groupby("porucha").typ.first()
    test = data[data.index >= TEST_OD]; stdays = len(test) * 600 / 86400
    curve = []
    for t in np.round(np.arange(0.50, 0.80001, 0.005), 3):
        c = caught(semi, t)
        d = dict(prah=t, alarmy_test_na_stanici_den=(test.skore_h > t).sum() / stdays, zachyceno_celkem=int(c.sum()))
        d.update({"zachyceno_" + k: int(v) for k, v in c.groupby(typ_of).sum().items()})
        curve.append(d)
    curve = pd.DataFrame(curve); curve.to_csv(args.out / "Tabulky" / "prah_alarmy_zachyceni.csv", index=False)
    print("zachyceno pri prahu modelu:", caught(semi, thr).groupby(typ_of).sum().to_dict())

    # stabilita: pocet stromu a seed
    ref = data.skore_h > thr; Xtr = data[tr][FEATURES]
    st = []
    for n in [100, 200, 300, 500]:
        for rs in range(1, 6):
            mm = IsolationForest(n_estimators=n, contamination=PARAMS["iforest_podil"], random_state=rs).fit(Xtr)
            s = -mm.score_samples(data[FEATURES]); f = s > -mm.offset_
            st.append(dict(stromu=n, seed=rs, jaccard=(f & ref).sum() / (f | ref).sum(), spearman=spearmanr(s, data.skore_h).statistic,
                           oznaceno=int(f.sum()), prah=-mm.offset_))
    stab = pd.DataFrame(st); stab.to_csv(args.out / "Tabulky" / "stabilita_stromy.csv", index=False)
    # stabilita: delka uceni, spolecna kontrolni cast = poslednich 20 % obdobi
    idx = data.index; t0, t1 = idx.min(), idx.max(); hold = data[idx >= t0 + (t1 - t0) * 0.8]
    fr = []
    for p in [0.4, 0.5, 0.6, 0.7, 0.8]:
        c_ = (t0 + (t1 - t0) * p).ceil("10min"); trm = idx + pd.Timedelta("10min") <= c_ - pd.Timedelta("3h")
        mm = IsolationForest(n_estimators=300, contamination=PARAMS["iforest_podil"], random_state=20261203).fit(data[trm][FEATURES])
        s = -mm.score_samples(hold[FEATURES])
        fr.append(dict(podil_uceni=p, intervalu_uceni=int(trm.sum()), prah=-mm.offset_,
                       alarmy_kontrola_na_stanici_den=(s > -mm.offset_).sum() / (len(hold) * 600 / 86400),
                       spearman_s_hodnoticim=spearmanr(s, hold.skore_h).statistic))
    frac = pd.DataFrame(fr); frac.to_csv(args.out / "Tabulky" / "stabilita_delka_uceni.csv", index=False)
    # permutacni vliv priznaku na testu
    rng = np.random.default_rng(1); Xt = test[FEATURES]; s0 = me.skore(m, Xt); f0 = s0 > thr
    pi = []
    for col in FEATURES:
        for r in range(5):
            Xp = Xt.copy(); Xp[col] = rng.permutation(Xp[col].to_numpy()); s = me.skore(m, Xp)
            pi.append(dict(priznak=col, opakovani=r, prumer_abs_zmeny_skore=np.abs(s - s0).mean(),
                           oznaceno=int((s > thr).sum()), oznaceno_puvodne=int(f0.sum()), zachovano=int(((s > thr) & f0).sum())))
    perm = pd.DataFrame(pi); perm.to_csv(args.out / "Tabulky" / "vliv_priznaku_permutace.csv", index=False)

    # grafy (zjednodusene; finalni podoba v REPORT.md byla kreslena stejnymi daty)
    W = 6.3; G = args.out / "Grafy"; plt.rcParams.update({"font.size": 8, "savefig.dpi": 300, "savefig.bbox": "tight"})
    bins = np.linspace(0.36, 0.78, 61)
    fig, ax = plt.subplots(figsize=(W, 2.6))
    for part, col, ls, lab in [("trenink", "#4C72B0", "-", "trénink"), ("test", "#C44E00", "--", "test od 8. 12.")]:
        ax.hist(data.skore_h[data.cast == part], bins=bins, histtype="step", color=col, lw=1.4, ls=ls,
                label=f"{lab} ({(data.cast == part).sum()} intervalů, {int((data.skore_h[data.cast == part] > thr).sum())} nad prahem)")
    ax.set_yscale("log"); ax.set_ylim(0.7, 8000); ax.vlines(thr, 0.7, 250, color="#333333", ls=":")
    ax.set_xlabel("skóre modelu (vyšší = neobvyklejší)"); ax.set_ylabel("počet 10min intervalů"); ax.legend(loc="upper right", frameon=False)
    fig.savefig(G / "01_rozdeleni_skore.png"); plt.close(fig)
    cv = curve[curve.prah <= 0.76]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(W, 2.8))
    a1.plot(cv.prah, cv.alarmy_test_na_stanici_den, color="#333333"); a1.set_yscale("log")
    a1.set_xlabel("práh skóre"); a1.set_ylabel("alarmy na stanici a den (test)")
    for col, lab, ls, mk in [("zachyceno_celkem", "celkem (ze 120)", "-", "o"), ("zachyceno_sum", "šum", "--", "s"),
                             ("zachyceno_mimo_rozsah", "mimo rozsah", "-.", "^"), ("zachyceno_posun", "posun", ":", "v"),
                             ("zachyceno_drift", "drift", (0, (5, 1, 1, 1)), "D")]:
        a2.plot(cv.prah, cv[col], ls=ls, marker=mk, markevery=8, ms=4, label=lab)
    a2.set_xlabel("práh skóre"); a2.set_ylabel("zachycené poruchy (typ: z 20)"); a2.legend(frameon=False)
    for ax in (a1, a2): ax.axvline(thr, color="#888888", ls=":")
    fig.tight_layout(); fig.savefig(G / "02_prah_alarmy_zachyceni.png"); plt.close(fig)
    print(f"Hotovo: {args.model}, {args.out}")


if __name__ == "__main__":
    main()

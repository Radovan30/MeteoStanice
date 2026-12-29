import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from detekce.hodnoceni import score, evaluate, relevant
from detekce.data import reference_labels
from detekce.experiment import to_segments
from detekce.d2_hampel import hampel_sensitivity
from detekce.d5_cusum import drift_onsets
from detekce.d6_isolation_forest import partition
from detekce.d7_vypadky import d7_gaps
from detekce.semisynteza import inject, verify


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.t = pd.date_range("2026-01-01", periods=10, freq="10s", tz="UTC")
        self.labels = pd.DataFrame([dict(stanice="A", typ="x", od=self.t[1], do=self.t[2]),
                                    dict(stanice="B", typ="y", od=self.t[5], do=self.t[5])])
        self.flags = pd.DataFrame(False, index=self.t, columns=["A", "B"])

    def test_micro_macro_and_types(self):
        self.flags.loc[self.t[[2, 4]], "A"] = True
        result = score({"D": self.flags}, self.labels, True)
        row = result["souhrn"].iloc[0]
        self.assertAlmostEqual(row.mikro_f1, 2 / 5)
        self.assertAlmostEqual(row.makro_f1, 0.25)
        self.assertEqual(result["zasahy"].iloc[0].posun_s, 10)
        self.assertEqual(result["typ_proti_normalu"].iloc[0].f1, 0.5)
        self.assertEqual(result["stanice"].iloc[0].nezname, 1)

    def test_silent_method_and_incomplete_labels(self):
        result = score({"D": self.flags}, self.labels, False)
        self.assertEqual(result["souhrn"].iloc[0].udalostni_recall, 0)
        self.assertNotIn("fp", result["stanice"])
        empty = score({"D": self.flags}, self.labels.iloc[:0], False)
        self.assertTrue(pd.isna(empty["souhrn"].iloc[0].udalostni_recall))

    def test_gap_excludes_neighbours(self):
        t = self.t[[0, 9]]
        row = d7_gaps(pd.DataFrame(dict(StationCode="A", MeasuredAt=t, CreatedAt=t))).iloc[0]
        self.assertEqual((row.od, row["do"], row.trvani_s), (self.t[1], self.t[8], 80))

    def test_two_gaps_and_delay_preserved(self):
        t = pd.date_range(self.t[0], periods=19, freq="10s")
        observed = t[[0, 8, 9, 18]]
        samples = pd.DataFrame(dict(StationCode="A", MeasuredAt=observed, CreatedAt=observed))
        samples.loc[1, "CreatedAt"] += pd.Timedelta(seconds=400)
        pm = pd.DataFrame({"A": 11.0}, index=t)
        result = to_segments({"D7 výpadek": pm > 0}, pm, d7_gaps(samples))
        self.assertEqual(len(result), 3)
        self.assertEqual(result.max_hodnota.dropna().tolist(), [400])

    def test_hampel_preserves_same_day_events_and_counts_each_once(self):
        t = pd.date_range(self.t[0], periods=500, freq="10s")
        pm = pd.DataFrame(10.0, index=t, columns=["A", "B"])
        pm.loc[t[[100, 120]], "A"] = 100.0
        pm.loc[t[200], "B"] = 100.0
        labels = pd.DataFrame([
            dict(stanice="A", typ="podpeti_napajeni", od=t[100], do=t[120]),
            dict(stanice="B", typ="podpeti_napajeni", od=t[100], do=t[120]),
            dict(stanice="A", typ="podpeti_napajeni", od=t[490], do=t[491]),
            dict(stanice="B", typ="porucha", od=t[200], do=t[200]),
        ])
        result = hampel_sensitivity(pm, labels, len(t) * 10 / 86400)
        self.assertEqual(len(result), 15)
        self.assertTrue(result.podpeti_celkem.eq(3).all())
        self.assertTrue(result.podpeti_zachyceno.eq(1).all())
        hits = result.filter(regex="^zachyceno_")
        self.assertEqual(hits.values.tolist(), [[True, False, False, True]] * 15)

    def test_d5_standing_alarm_not_new(self):
        hourly = pd.date_range(self.t[0], periods=5, freq="h")
        labels = pd.DataFrame([dict(stanice="A", typ="drift", od=hourly[2], do=hourly[4])])
        flags = pd.DataFrame({"A_alarm": True}, index=hourly)
        self.assertFalse(drift_onsets(flags, labels).iloc[0].novy_alarm)
        flags.iloc[2, 0] = False
        self.assertEqual(drift_onsets(flags, labels).iloc[0].posun_s, 7200)
        self.assertTrue(evaluate(pd.DataFrame(), labels, 1, ["D5 CUSUM"]).empty)
        self.assertTrue(score({"D5 CUSUM": flags}, labels, False)["souhrn"].empty)

    def test_forest_guard(self):
        index = pd.date_range(self.t[0], periods=101, freq="10min")
        parts = partition(index)
        self.assertEqual((parts == "odstup").sum(), 18)
        self.assertEqual(index[parts == "test"].min(), index[60])
        self.assertEqual(index[parts == "trenink"].max(), index[41])

    def test_injected_delay_accepts_microsecond_export(self):
        times = pd.date_range(self.t[0], periods=10 * 8640, freq="10s").as_unit("us")
        samples = pd.DataFrame(dict(StationCode="A", MeasuredAt=times, CreatedAt=times,
                                    Pm25=20.0, Pm1=15.0))
        pm = pd.DataFrame({"A": 20.0}, index=times)
        changed, labels = inject(samples, pm, pd.DataFrame(), times[0], 1)
        checks = verify(samples, changed, labels)
        self.assertTrue(checks.loc[checks.typ == "zpozdeni", "ok"].item())
        self.assertTrue(samples.CreatedAt.equals(samples.MeasuredAt))

    def test_annotations_by_domain(self):
        samples = pd.DataFrame(dict(StationCode=["A", "B"], StationId=["a","b"],
                                    MeasuredAt=self.t[:2], BatteryVoltage=[3.0,4.0]))
        ann = pd.DataFrame(dict(Id=range(4), StationId=["","a","b","a"],
                                Category=["PowerIntervention","SensorFault","Other","Maintenance"],
                                IsAnomaly=["t","true","1","f"], StartsAt=self.t[:4], EndsAt=self.t[4:8]))
        with TemporaryDirectory() as tmp:
            ann.to_csv(Path(tmp)/"StationAnnotations.csv", index=False)
            labels = reference_labels(Path(tmp), pd.DataFrame(), {"a":"A","b":"B"}, {}, samples)
        self.assertEqual(len(relevant(labels, "D7")), 3)
        self.assertEqual(len(relevant(labels, "D1")), 2)
        self.assertEqual(set(relevant(labels, "D1").stanice), {"A"})


if __name__ == "__main__":
    unittest.main()

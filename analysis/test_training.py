from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

import pandas as pd
from train_models import periods
from training_metrics import report


class TrainingTests(unittest.TestCase):
    def test_split_rejects_leakage_and_unaligned_dates(self):
        for start in ['2026-01-05T01:00Z', '2026-01-05T03:01Z']:
            with self.assertRaises(ValueError):
                periods('2026-01-01', '2026-01-05', start, '2026-01-09')
        train, test = periods('2026-01-01', '2026-01-05', '2026-01-05T04:00+01:00', '2026-01-09')
        self.assertEqual(test[0] - train[1], pd.Timedelta('3h'))

    def metrics(self, data):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            target = Path(tmp)
            results = report(data, target, ('start','end'))
            self.assertEqual(json.loads((target/'metrics.json').read_text(encoding='utf8')), results)
            return results

    def example(self):
        start = pd.Timestamp('2026-01-01', tz='UTC')
        frame = pd.DataFrame([
            ('A',0,0,'background',1), ('A',1,0,'background',1),
            ('A',3,0,'background',1), ('A',4,0,'background',0),
            ('B',4,0,'background',1), ('A',1,1,'spicka',1),
            ('A',3,2,'drift',1), ('A',4,2,'drift',1)],
            columns=['station','minute','seed','kind','forest_alert'])
        frame['utc'] = start + pd.to_timedelta(frame.minute*10, unit='min')
        return frame

    def test_original_alarm_is_not_a_new_hit(self):
        stats, = self.metrics(self.example())
        self.assertEqual((stats['hit'],stats['cases']), (1,2))
        self.assertEqual(stats['median_coverage_hits'], .5)
        self.assertEqual(stats['runs'],3)  # gap and station change split the run
        self.assertEqual(stats['paired_fp'],2)
        self.assertAlmostEqual(stats['precision'],.6)
        self.assertNotIn('type_macro_f1',stats)

    def test_no_hits(self):
        stats, = self.metrics(self.example().assign(forest_alert=0))
        self.assertIsNone(stats['median_coverage_hits'])
        self.assertIsNone(stats['precision'])
        self.assertEqual(stats['f1'],0)

    def test_classification_and_abstention(self):
        df = self.example().assign(tree_alert=0, proposal='background')
        df.loc[df.seed == 1, ['tree_alert','proposal']] = [1,'spicka']
        df['hybrid_alert'] = df[['forest_alert','tree_alert']].max(axis=1)
        forest, tree, hybrid = self.metrics(df)
        self.assertEqual(tree['first_correct'],1)
        self.assertEqual(hybrid['unknown'],1)
        self.assertEqual(hybrid['first_correct'],0)
        self.assertEqual(forest['hit'],1)

    def test_invalid_inputs_are_not_counted(self):
        df = self.example()
        missing = df.assign(forest_alert=df.forest_alert.astype(float))
        missing.loc[6, 'forest_alert'] = float('nan')
        duplicate = pd.concat([df, df.iloc[[-1]]])
        mixed = df.copy()
        mixed.loc[7, 'station'] = 'B'
        hybrid = df.assign(tree_alert=0, proposal='background', hybrid_alert=0)
        for key, invalid in [('missing', missing), ('duplicate', duplicate),
                             ('station', mixed), ('hybrid', hybrid),
                             ('text', df.assign(forest_alert='0'))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.metrics(invalid)

    def test_missing_original_is_an_error(self):
        with self.assertRaises(ValueError):
            self.metrics(self.example().drop(index=3))


if __name__ == '__main__':
    unittest.main()


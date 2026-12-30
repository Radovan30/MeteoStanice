import unittest
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
import pandas as pd
import numpy as np
from interval_quality import load, report, CODES

DATA = Path(__file__).parent / 'fixtures' / 'pm25'

class IntervalTests(unittest.TestCase):
    def setUp(self):
        self.x = load(DATA / 'clean.csv')

    def test_control_and_recovery(self):
        self.assertEqual(0, report(self.x)[CODES].sum().sum())
        log=StringIO()
        with redirect_stdout(log):
            report(load(DATA / 'faults.csv'),self.x,DATA/'labels.csv')
        self.assertEqual(6,log.getvalue().count(' pass'))
        self.assertIn('outside labels: 2',log.getvalue())
        for name in ['spike','freeze','shift','noise','ramp','weak']:
            log=StringIO()
            with redirect_stdout(log):
                report(load(DATA/'single'/(name+'.csv')),self.x,DATA/'single'/(name+'_labels.csv'))
            self.assertIn(' pass',log.getvalue(),name)

    def test_missing_station(self):
        self.x.iloc[-60:,2]=np.nan
        frame=report(self.x)
        self.assertTrue(frame.iloc[-1][CODES].isna().all())
        self.assertTrue(frame.iloc[-3:][CODES[3]].isna().all())
        self.assertEqual(0,frame.iloc[-1].valid_samples)

    def test_future_and_alignment(self):
        prior=report(self.x.iloc[:360])
        self.x.iloc[360,0]=150
        after=report(self.x)
        pd.testing.assert_frame_equal(prior,after.iloc[:len(prior)])
        with self.assertRaises(ValueError):
            report(self.x.iloc[1:])
        with self.assertRaises(ValueError):
            report(self.x,self.x.iloc[:,1:])

    def test_constant_across_boundary(self):
        self.x.iloc[346:376,0]=20.
        frame=report(self.x)
        self.assertFalse(frame.iloc[15][CODES[1]])
        self.assertTrue(frame.iloc[18][CODES[1]])
        self.x.iloc[360,0]=np.nan
        self.assertFalse(report(self.x)[CODES[1]].any())

    def test_noise_requires_pairs(self):
        self.x.iloc[0:60,0]=np.nan
        self.x.iloc[:45,0]=20+6*(-1.)**np.arange(45)
        self.assertTrue(pd.isna(report(self.x).iloc[0][CODES[2]]))
        self.x.iloc[45,0]=14
        self.assertTrue(report(self.x).iloc[0][CODES[2]])

    def test_invalid_input(self):
        for rows in ['2026-01-01T00:00:01Z,001,1','2026-01-01,001,1\n2026-01-01,001,2']:
            with self.assertRaises(ValueError):
                load(StringIO('time,station,pm25\n'+rows))


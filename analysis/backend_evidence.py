"""Compare operational references with exported aggregates, not live API availability."""
import argparse
from pathlib import Path

import pandas as pd

from prepare_db_export import single


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path, help="Existing real anomaly_detection output")
    args = parser.parse_args()
    tables = args.out / "Tabulky"
    labels = pd.read_csv(tables / "referencni_anomalie.csv")
    stations = pd.read_csv(single(args.folder, "Stations"))
    measurements = pd.read_csv(single(args.folder, "Measurements"))
    flags = pd.read_csv(single(args.folder, "MeasurementQualityFlags"))
    measurements["stanice"] = measurements.StationId.map(stations.set_index("Id").StationCode)
    measurements["end"] = pd.to_datetime(measurements.MeasuredAt, utc=True)
    rows = []
    for lab in labels[labels.oblast == "provoz"].itertuples():
        start, end = [pd.Timestamp(t, tz="Europe/Prague").tz_convert("UTC") for t in (lab.od, lab.do)]
        # Half-open aggregate windows overlapping a positive duration of the incident.
        expected = pd.date_range(start.floor("10min") + pd.Timedelta("10min"), end.ceil("10min"), freq="10min")
        part = measurements[(measurements.stanice == lab.stanice) & measurements.end.isin(expected)]
        evidence = flags[flags.MeasurementId.isin(part.Id)]
        rows.append(dict(stanice=lab.stanice, od_utc=start, do_utc=end, typ=lab.typ,
                         intervalu=len(expected), chybi=len(expected.difference(part.end)),
                         neuplne=int((part.ReceivedSampleCount < part.ExpectedSampleCount).sum()),
                         s_priznakem=evidence.MeasurementId.nunique(),
                         kontroly=";".join(map(str, sorted(evidence.QualityCheckId.unique())))))
    pd.DataFrame(rows).to_csv(tables / "backend_provoz.csv", index=False)


if __name__ == "__main__":
    main()

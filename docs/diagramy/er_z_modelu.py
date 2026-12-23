"""Vygeneruje docs/diagramy/04_databaze.md (ER diagramy v Mermaid) z modelu EF Core.

Zdrojem je MeteoStanice.Data/Migrations/MeteoDbContextModelSnapshot.cs, takze diagram odpovida
posledni migraci. Po zmene databazoveho modelu staci spustit (ze slozky repozitare):

    python docs/diagramy/er_z_modelu.py
"""
from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE.parents[1] / "MeteoStanice.Data" / "Migrations" / "MeteoDbContextModelSnapshot.cs"
OUT = HERE / "04_databaze.md"
INIT = ('%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", '
        '"fontSize": "14px"}, "er": {"layoutDirection": "TB"}}}%%')

TYPES = [("character varying", "varchar"), ("timestamp with time zone", "timestamptz"),
         ("double precision", "float8"), ("integer", "int"), ("boolean", "bool")]

# Popis vazeb (cesky) podle navigacnich vlastnosti modelu
LABELS = {
    ("Stations", "SensorSamples"): "měří",
    ("Stations", "Measurements"): "agregáty",
    ("Stations", "DeviceEvents"): "hlásí",
    ("Stations", "SampleUploadBatches"): "odesílá",
    ("Stations", "StationAnnotations"): "deník zásahů",
    ("Stations", "StationSettings"): "nastavení",
    ("Measurements", "MeasurementQualityFlags"): "příznaky",
    ("SensorChannels", "MeasurementQualityFlags"): "kanál",
    ("QualityChecks", "MeasurementQualityFlags"): "kontrola",
}

# Vybrane sloupce pro prehledove diagramy v diplomove praci (kap. 4.2)
CORE = {
    "Stations": "Id StationGuid StationCode HardwareId LocationText FirmwareVersion ProtocolVersion Sps30CorrectionPercent LastSeenAt IsActive",
    "SensorSamples": "Id StationId SequenceNumber MeasuredAt CreatedAt TemperatureCelsius HumidityPercent PressureHpa Pm1 Pm25 Pm10 TypicalParticleSize BatteryVoltage Sps30Status ReceiveCount",
    "Measurements": "Id StationId SequenceNumber MeasuredAt TemperatureCelsius HumidityPercent PressureHpa Pm25 Pm10 ExpectedSampleCount ReceivedSampleCount Status",
    "DeviceEvents": "Id StationId EventGuid OccurredAt Severity Category Code Message",
    "SampleUploadBatches": "Id StationId ReceivedAt StoredCount DuplicateCount RejectedCount MaxDelaySeconds QueuePendingCount DroppedRamCount DroppedFlashCount",
    "StationAnnotations": "Id StationId StartsAt EndsAt Category Title IsAnomaly",
    "StationSettings": "Id StationId MeasurementIntervalMinutes SamplePeriodSeconds Version",
}
QUALITY = {
    "Measurements": "Id StationId MeasuredAt Status",
    "MeasurementQualityFlags": "Id MeasurementId SensorChannelId QualityCheckId Severity Message CreatedAt",
    "SensorChannels": "Id Code Name Unit",
    "QualityChecks": "Id Code Name Description DefaultSeverity Enabled",
}


def parse():
    text = SNAPSHOT.read_text(encoding="utf-8-sig")
    tables, relations = {}, []
    entity_to_table = {}
    blocks = text.split("modelBuilder.Entity(")[1:]
    for block in blocks:
        entity = re.match(r'"MeteoStanice\.Data\.Entities\.(\w+)"', block).group(1)
        table = re.search(r'b\.ToTable\("(\w+)"', block)
        if table:
            entity_to_table[entity] = table.group(1)
    for block in blocks:
        entity = re.match(r'"MeteoStanice\.Data\.Entities\.(\w+)"', block).group(1)
        table = re.search(r'b\.ToTable\("(\w+)"', block)
        if table:
            cols = {}
            for dtype, name, cfg in re.findall(r'b\.Property<([^>]+)>\("(\w+)"\)(.*?);', block, re.S):
                sql = re.search(r'HasColumnType\("([^"]+)"\)', cfg)
                if not sql:
                    continue
                t = re.sub(r"\(\d+\)", "", sql.group(1))
                for a, b in TYPES:
                    t = t.replace(a, b)
                nullable = dtype.endswith("?") or (dtype == "string" and ".IsRequired()" not in cfg)
                cols[name] = (t, nullable)
            keys = re.findall(r'b\.HasKey\("(\w+)"\)', block)
            unique = [re.findall(r'"(\w+)"', u) for u in re.findall(r'b\.HasIndex\(([^)]*)\)\s*\.IsUnique\(\)', block)]
            tables[table.group(1)] = {"cols": cols, "pk": keys, "unique": unique, "fk": set()}
        for target, _nav, _kind, _inverse, fk, cfg in re.findall(
                r'b\.HasOne\("MeteoStanice\.Data\.Entities\.(\w+)", "(\w+)"\)\s*\.(WithMany|WithOne)\(([^)]*)\)\s*\.HasForeignKey\(([^)]*)\)(.*?);',
                block, re.S):
            child = entity_to_table[entity]
            parent = entity_to_table[target]
            fk_col = re.findall(r'"(\w+)"', fk)[0]
            required = ".IsRequired()" in cfg
            relations.append((parent, child, fk_col, required))
    for parent, child, fk_col, _ in relations:
        tables[child]["fk"].add(fk_col)
    return tables, relations


def column_line(table, name, info):
    t, nullable = info
    keys = []
    if name in table["pk"]:
        keys.append("PK")
    if name in table["fk"]:
        keys.append("FK")
    if [name] in table["unique"]:
        keys.append("UK")
    comment = []
    composite = [u for u in table["unique"] if len(u) > 1 and name in u]
    if composite:
        comment.append("unikátní s " + ", ".join(c for c in composite[0] if c != name))
    if nullable:
        comment.append("null")
    line = f"        {t} {name}"
    if keys:
        line += " " + ", ".join(keys)
    if comment:
        line += f' "{"; ".join(comment)}"'
    return line


def diagram(tables, relations, selection=None):
    names = list(selection) if selection else list(tables)
    lines = [INIT, "erDiagram"]
    for parent, child, fk_col, required in relations:
        if parent in names and child in names:
            one_to_one = [fk_col] in tables[child]["unique"]
            left = "||" if required else "|o"
            right = "o|" if one_to_one else "o{"
            label = LABELS.get((parent, child), fk_col)
            lines.append(f'    {parent} {left}--{right} {child} : "{label}"')
    for name in names:
        t = tables[name]
        cols = selection[name].split() if selection else list(t["cols"])
        lines.append(f"    {name} {{")
        lines.extend(column_line(t, c, t["cols"][c]) for c in cols)
        lines.append("    }")
    return "\n".join(lines)


def main():
    tables, relations = parse()
    body = f"""# Databáze (ER diagramy)

Diagramy jsou vygenerované skriptem `er_z_modelu.py` z modelu EF Core
(`MeteoStanice.Data/Migrations/MeteoDbContextModelSnapshot.cs`); ručně je neupravujte, po změně modelu
skript spusťte znovu. Typy odpovídají PostgreSQL (`varchar`, `timestamptz`, `float8`), poznámka `null`
označuje sloupec, který smí být prázdný, „unikátní s …“ složený unikátní index.

## Přehled: stanice, vzorky, agregáty a události (diplomová práce, kap. 4.2)

Vybrané sloupce; úplný seznam je v posledním diagramu.

```mermaid
{diagram(tables, relations, CORE)}
```

## Příznaky kvality (diplomová práce, kap. 4.2)

```mermaid
{diagram(tables, relations, QUALITY)}
```

## Úplný model (všechny tabulky a sloupce)

```mermaid
{diagram(tables, relations)}
```
"""
    OUT.write_text(body, encoding="utf-8")
    print(f"Zapsáno {OUT} ({len(tables)} tabulek, {len(relations)} vazeb)")


if __name__ == "__main__":
    main()

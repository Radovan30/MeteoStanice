# Analytická část: detekce anomálií D1–D7 a vyhodnocení

Dávkové zpracování exportu databáze skriptem `analysis/anomaly_detection.py` (balíček `analysis/detekce`).
Detektory pracují nad desetisekundovou mřížkou PM2,5 (D1–D4), minutovými mediány (D3, D5),
desetiminutovými příznaky (D6) a časy vzorků (D7). Původní data se nemění.

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart TB
    EXP[("Export CSV z PostgreSQL<br/>SensorSamples, Stations,<br/>DeviceEvents, StationAnnotations")] --> LOAD["Načtení a příprava<br/>data.py: load(), grid()<br/>10s mřížka, platné PM jen při stavu SPS30 OK"]
    EXP --> REF["Referenční anomálie<br/>úseky podpětí (napětí &lt; 3,2 V)<br/>+ anotace IsAnomaly<br/>oblast senzor / provoz"]
    LOAD --> D1["D1 rozsah<br/>PM2,5 mimo 0–1 000 µg/m³"]
    LOAD --> D2["D2 Hampelův filtr<br/>okno 5 min, k = 4"]
    LOAD --> D3["D3 porovnání stanic<br/>log-poměr k mediánu stanic,<br/>základ 6 h, k = 6, ≥ 5 µg/m³"]
    LOAD --> D4["D4 zamrzlá hodnota<br/>≥ 30 stejných vzorků"]
    LOAD --> D5["D5 CUSUM<br/>drift poměru k ostatním"]
    D3 -- "rezidua" --> D6["D6 Isolation Forest<br/>6 příznaků po 10 min,<br/>učení na prvních 60 %"]
    LOAD --> D7["D7 výpadky a pozdní doručení<br/>mezera &gt; 60 s, zpoždění &gt; 60 s"]
    D1 & D2 & D3 & D4 --> SEG["Segmenty<br/>označené vzorky do 60 s od sebe"]
    D6 --> SEG
    D7 --> SEG
    SEG --> EPI["Epizody (D1–D4)<br/>doložená technická / společná událost /<br/>mimo rozsah / jedna stanice"]
    SEG --> EVAL["Hodnocení<br/>zachycení referencí podle oblasti,<br/>alarmy za den, test od 8. 12."]
    REF --> EVAL
    REF --> EPI
    D5 --> STATS["Statistiky alarmů CUSUM<br/>(mimo událostní hodnocení)"]
    EVAL --> OUT[("Výsledky<br/>Tabulky/*.csv, Grafy/*.png,<br/>vysledky.json")]
    EPI --> OUT
    STATS --> OUT
```

**Použití v diplomové práci:** kap. 4.5 a 5 (zatím bez obrázku; lze doplnit).

**Zdroj v kódu:** `analysis/anomaly_detection.py`, `analysis/detekce/` (`data.py`, `d1_rozsah.py` …
`d7_vypadky.py`, `segmenty.py`, `hodnoceni.py`), popis metod v `analysis/docs/metody/`.

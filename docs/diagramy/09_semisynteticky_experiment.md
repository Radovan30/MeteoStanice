# Semisyntetický experiment

Poruchy se vkládají do kopie reálných dat testovací části. Za zachycení se počítá jen nový alarm,
který v běhu nad stejnými daty bez vložené poruchy nebyl.

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart TB
    R[("Reálné 10s vzorky<br/>18. 11. – 20. 12. 2026")] --> BASE["Základní běh D1–D7<br/>bez vložených poruch"]
    R --> COPY["Kopie dat"]
    SEED["Seed 1–20"] --> INJ
    COPY --> INJ["Vložení 8 poruch (semisynteza.py)<br/>mimo rozsah, špička, zamrznutí, posun,<br/>drift, šum, výpadek, zpoždění<br/>test od 8. 12. + 3 h, mimo známé události ±6 h,<br/>jedna stanice, odstup 6 h"]
    INJ --> CHK["Kontrola vložení<br/>změnila se data právě podle tabulky poruch,<br/>okolí ±1 h beze změny<br/>(kontrola_vlozeni.csv)"]
    INJ --> RUN["Běh D1–D7 nad daty<br/>s poruchami"]
    BASE --> CMP["Nový alarm =<br/>alarm s poruchou ∧ ne alarm bez poruchy"]
    RUN --> CMP
    CMP --> TAB[("Zachycení podle metody a typu<br/>(20 poruch na typ),<br/>Wilsonův interval 95 %")]
```

**Použití v diplomové práci:** kap. 3.4.3 a 5.10 (zatím bez obrázku; lze doplnit).

**Zdroj v kódu:** `analysis/semisyntetika.py`, `analysis/detekce/semisynteza.py`,
`analysis/docs/metody/semisynteticka_data.md`.

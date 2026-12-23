# Diagramy systému MeteoStanice

Všechna schémata projektu jsou zde v souborech Markdown jako diagramy [Mermaid](https://mermaid.js.org/).
GitHub, Visual Studio Code i Visual Studio je zobrazí přímo. Jeden soubor = jedno téma; každý obsahuje
diagram, krátký popis, místo použití v diplomové práci a odkaz na zdroj v kódu.

| Soubor | Diagram | Typ | Diplomová práce |
|---|---|---|---|
| [01_architektura_systemu.md](01_architektura_systemu.md) | Celková architektura systému | flowchart | kap. 3.6.1 |
| [02_blokove_schema_stanice.md](02_blokove_schema_stanice.md) | Blokové schéma měřicí stanice | flowchart | kap. 3.1.1 |
| [03_tok_dat.md](03_tok_dat.md) | Tok dat od senzorů do databáze | flowchart | kap. 3.6.2 |
| [04_databaze.md](04_databaze.md) | ER diagramy databáze (přehled, příznaky kvality, úplný model) | erDiagram | kap. 4.2 |
| [05_sekvence_registrace_upload.md](05_sekvence_registrace_upload.md) | Registrace stanice a odeslání měření | sequenceDiagram | kap. 4.3 |
| [06a_provozni_stavy_stanice.md](06a_provozni_stavy_stanice.md) | Provozní stavy firmwaru | stateDiagram | kap. 4.3 |
| [06b_upload_worker.md](06b_upload_worker.md) | Vlákno pro odesílání dat | flowchart | kap. 4.3 |
| [07_datovy_retezec_zdroje_chyb.md](07_datovy_retezec_zdroje_chyb.md) | Datový řetězec, zdroje chyb a metadata | flowchart | kap. 1.3.2 |
| [08_analyticka_cast_detekce.md](08_analyticka_cast_detekce.md) | Analytická část: detekce D1–D7 a vyhodnocení | flowchart | kap. 4.5, 5 |
| [09_semisynteticky_experiment.md](09_semisynteticky_experiment.md) | Semisyntetický experiment | flowchart | kap. 3.4.3, 5.10 |
| [10_model_d6.md](10_model_d6.md) | Uložený model D6: učení, export, použití | flowchart | kap. 4.6, 5.7 |
| [11_vyhodnoceni_obdobi_backend.md](11_vyhodnoceni_obdobi_backend.md) | Vyhodnocení období v backendu (GET /api/analysis) | sequenceDiagram | neuvádí se |
| [12_hlavni_smycka_firmware.md](12_hlavni_smycka_firmware.md) | Hlavní smyčka firmwaru (podrobně) | flowchart | podklad ke kap. 4.3 |
| [13_upload_worker_podrobne.md](13_upload_worker_podrobne.md) | Vlákno pro odesílání dat (podrobně) | flowchart | podklad ke kap. 4.3 |

## Jednotná pravidla

- Každý diagram začíná stejnou konfigurací:
  `%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, …}}%%`.
- Popisky česky, názvy tabulek, tříd a endpointů tak, jak jsou v kódu.
- Čárkovaně (`stroke-dasharray`) jsou části, které nejsou součástí ověřeného prototypu.
- Diagramy databáze se negenerují ručně: `python docs/diagramy/er_z_modelu.py` je vytvoří z modelu
  EF Core (`MeteoDbContextModelSnapshot.cs`). Po každé migraci skript spusťte znovu.
- Při změně kódu se upraví příslušný diagram v tomto adresáři; jiné kopie diagramů se neudržují.

## Obrázky pro diplomovou práci

Obrázky (SVG, PNG) se z těchto souborů vytvářejí nástrojem Mermaid CLI a do repozitáře se neukládají:

```powershell
npx -p @mermaid-js/mermaid-cli mmdc -i docs/diagramy/03_tok_dat.md -o obrazky/03_tok_dat.svg
```

Pro soubor Markdown vytvoří `mmdc` jeden obrázek pro každý blok `mermaid` (přípona `-1`, `-2`, …).

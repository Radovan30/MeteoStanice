# Hlavní smyčka firmwaru (podrobně)

Běžný průchod hlavní smyčkou `Program.Main` od zapnutí po čekání na další 10s cyklus, včetně vstupu do konfiguračního režimu (SoftAP). Výjimky a restart popisuje dokument FIRMWARE_ESP32.md, část 6.

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart TD
    A([Zapnutí nebo restart]) --> B[Konfigurace a identita, inicializace desky, vypnutí AP]
    B --> C[Obnova front, nový BootId, událost DeviceStarted]
    C --> D[Pokus o Wi-Fi, NTP a kontrolu API]
    D --> E[Spuštění uploadu a watchdogu]
    E --> F[Začátek cyklu: Feed, kontrola stavu Wi-Fi]
    F --> G{Požadavek setupu?}
    G -->|Ano| H[Pozastavit dohled a upload, odpojit klienta, spustit SoftAP]
    H -->|Uložit| H
    H -->|Další stisk GPIO35| I[Ukončit AP, načíst konfiguraci, obnovit připojení a dohled]
    I --> F
    G -->|Ne| J[Čtení napájení a všech senzorů]
    J --> K{SPS30 připraven nebo již proběhlo 12 cyklů?}
    K -->|Ano| L{Platný čas a nový desetisekundový úsek?}
    L -->|Ano| M[Pokus o vložení vzorku do RAM]
    K -->|Ne| N[Aktualizace stavu senzorů]
    L -->|Ne| N
    M --> N
    N --> O{Požadavek setupu?}
    O -->|Ano| H
    O -->|Ne| P[Kontrola termínu NTP, displej, čekání na další hranici nebo tlačítko]
    P --> F
```

**Použití v diplomové práci:** podklad pro kap. 4.3 (v práci je zjednodušený stavový diagram, soubor 06a).

**Zdroj v kódu:** firmware `MeteoStanice/Program.cs`.

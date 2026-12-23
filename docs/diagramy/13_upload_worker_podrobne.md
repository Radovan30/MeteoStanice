# Vlákno pro odesílání dat (podrobně)

Jeden průchod `NanoUploadWorker`: nejvýše jedna událost, potom přesun úplných bloků po šesti vzorcích z RAM do flash a odeslání dávky z flash, případně z RAM. Zjednodušená verze pro diplomovou práci je v souboru 06b.

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart TD
    A[Kontrola workeru] --> B{Pozastaven?}
    B -->|Ano| A
    B -->|Ne| C[Kontrola a případná obnova Wi-Fi]
    C --> D{Wi-Fi připojena, fronta neprázdná a nastal termín?}
    D -->|Ne| A
    D -->|Ano| E[Pokus o jednu čekající událost]
    E -->|Úspěch| F[Odebrat potvrzenou událost, pauza 1 s]
    F --> A
    E -->|Bez úspěšně odeslané události| G[Přesun úplných bloků po 6 z RAM do flash]
    G --> H{Vzorky ve flash?}
    H -->|Ano| I[Nejstarších až 6 z flash]
    H -->|Ne| J[Až 6 z RAM, obvykle 1]
    I --> K{Výsledek přenosu vzorků}
    J -->|Jsou vzorky| K
    J -->|Prázdná RAM| A
    K -->|HTTP 2xx| L[Odebrat dávku, pauza 1 s]
    K -->|Trvalé odmítnutí| M[Vyřadit dávku, zvýšit počitadlo odmítnutých]
    K -->|Dočasná chyba| N[Pokus uložit i zbytek RAM do flash, opakování za 60 s]
    L --> A
    M --> A
    N --> A
```

**Použití v diplomové práci:** podklad pro kap. 4.3 (v práci je zjednodušená verze, soubor 06b).

**Zdroj v kódu:** firmware `MeteoStanice/NanoUploadWorker.cs`.

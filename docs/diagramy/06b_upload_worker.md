# Vlákno pro odesílání dat (NanoUploadWorker)

Odesílání běží souběžně s měřicí smyčkou: nejprve provozní události, potom vzorky z fronty ve flash
v dávkách po šesti a nakonec čerstvé vzorky z RAM.

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart TB
    S((Start vlákna)) --> W
    W["Čekání 1 s"] --> P{"Setup režim?"}
    P -- ano --> PZ["Pozastaveno do konce<br/>setup režimu"] --> W
    P -- ne --> C{"Wi-Fi připojeno?"}
    C -- ne --> R["Obnova připojení Wi-Fi"] --> W
    C -- ano --> D{"Data ve frontách?"}
    D -- ne --> W
    D -- ano --> O["Odeslání: nejprve události, pak vzorky<br/>(fronta ve flash v dávkách po 6, potom RAM)"]
    O --> H{"Odpověď HTTP 2xx?"}
    H -- ano --> OK["Odstranění odeslaných záznamů z fronty,<br/>další pokus za 1 s"] --> W
    H -- ne --> E["Vzorky zůstávají ve frontě ve flash paměti,<br/>další pokus za 60 s"] --> W
```

**Použití v diplomové práci:** kap. 4.3, obrázek „Vývojový diagram vlákna pro odesílání dat“.

**Zdroj v kódu:** firmware `NanoUploadWorker`. Podrobnější průchod (události, přesun bloků do flash, trvalé odmítnutí) je v souboru [13_upload_worker_podrobne.md](13_upload_worker_podrobne.md).

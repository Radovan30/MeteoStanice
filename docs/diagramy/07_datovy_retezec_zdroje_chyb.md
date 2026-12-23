# Datový řetězec, zdroje chyb a metadata

Chyba může vzniknout v kterékoli části řetězce od senzoru po databázi. Ke každé vrstvě jsou uvedeny
typické zdroje chyb a metadata, která pomáhají odlišit chybu od skutečné změny prostředí
(podle Teh et al. [9], příručky JRC [11] a Janoška et al. [32]).

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart LR
    subgraph V1["Snímací vrstva"]
        S1["Senzor a prostředí"]
    end
    subgraph V2["Převod a sběr"]
        S2["Firmware stanice"]
    end
    subgraph V3["Komunikační vrstva"]
        S3["Přenos dat"]
    end
    subgraph V4["Aplikační a databázová vrstva"]
        S4["Server, databáze, zpracování"]
    end
    S1 --> S2 --> S3 --> S4

    E1["Šum, drift, stárnutí, znečištění,<br/>křížová citlivost, vlhkost,<br/>umístění a proudění vzduchu"] -.- S1
    E2["Konfigurace, převod jednotek,<br/>saturace rozsahu, interval vzorkování,<br/>čas zařízení, restart, změna firmwaru"] -.- S2
    E3["Ztráta, poškození, zpoždění<br/>a opakované doručení záznamu"] -.- S3
    E4["Schéma, jednotky, časová pásma,<br/>slučování, filtrace, agregace,<br/>přepis původních hodnot"] -.- S4

    M1["Identifikátor stanice a veličiny,<br/>stav senzoru, napájení"] -.- S1
    M2["Verze firmwaru a konfigurace,<br/>časová synchronizace, restarty"] -.- S2
    M3["Čas měření a čas přijetí,<br/>pořadové číslo zprávy"] -.- S3
    M4["Verze zpracování, příznaky kvality,<br/>zachování původních hodnot"] -.- S4

    classDef err fill:#fbe9e7,stroke:#b23c17,color:#4a1a0b;
    classDef meta fill:#e8f1ec,stroke:#2e6b4f,color:#173626;
    class E1,E2,E3,E4 err;
    class M1,M2,M3,M4 meta;
```

Červeně jsou typické zdroje chyb, zeleně metadata potřebná k jejich rozlišení.

**Použití v diplomové práci:** kap. 1.3.2, obrázek „Datový řetězec senzorické stanice, typické zdroje chyb
a metadata potřebná k jejich rozlišení“.

**Zdroj:** text kap. 1.3 diplomové práce.

# Architektura systému

Čtyři části prototypu: měřicí stanice, serverová část s databází, desktopová aplikace pro dohled
a analytická část. Čárkovaně jsou části, které nejsou součástí ověřeného prototypu
(webová ukázka je rozpracovaná a v diplomové práci se neuvádí).

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart LR
    subgraph ST["Měřicí stanice (3×) – ESP32 TTGO T-Display, .NET nanoFramework 0.4.x"]
        direction TB
        SEN["SHT40 · BMP280 · SPS30<br/>(sběrnice I²C)"]
        FW["Firmware MeteoStanice<br/>10s vzorky, startovací brána SPS30,<br/>upload worker, watchdog"]
        CFG[("Flash: konfigurace a identita,<br/>fronta vzorků (4 320), fronta událostí (16)")]
        SEN --> FW
        CFG --- FW
    end
    NTP["NTP server<br/>pool.ntp.org"] -. "UDP 123" .-> FW
    FW -- "HTTP POST JSON (protokol 2)<br/>/api/samples, /api/events<br/>hlavička X-Api-Key" --> API
    subgraph SRV["Server (Docker, Synology NAS)"]
        direction TB
        API["MeteoStanice.Api<br/>ASP.NET Core (.NET 10)<br/>registrace, příjem, deduplikace,<br/>10min agregace (worker)"]
        QC["MeteoStanice.Quality<br/>pravidlová kontrola kvality"]
        ANA["MeteoStanice.Analysis<br/>vyhodnocení období: D1–D4, D7,<br/>model D6 (ONNX), typ vady<br/>GET /api/analysis"]
        EF["MeteoStanice.Data<br/>EF Core 10 + Npgsql"]
        DB[("PostgreSQL 17")]
        HUB["SignalR hub<br/>/hubs/meteo"]
        API --> QC
        API --> ANA
        API --> EF --> DB
        API --> HUB
    end
    DB -- "LISTEN/NOTIFY + čtení" --> MON["MeteoStanice.Monitor (WPF)<br/>živé 10s hodnoty, stav stanic,<br/>alarmy, grafy 1–24 h"]
    DB -- "export CSV" --> AN["Analytická část (Python)<br/>statistika, porovnání stanic,<br/>detekce D1–D7, uložený model D6"]
    AN -. "model.onnx" .-> ANA
    HUB -.-> WEB["MeteoStanice.Web (Blazor)<br/>ukázka: monitoring a vyhodnocení období<br/>(rozpracováno)"]
    API -.-> WEB
    classDef plan stroke-dasharray: 5 5,fill:#ffffff,color:#555555;
    class WEB plan;
```

**Použití v diplomové práci:** kap. 3.6.1, obrázek „Celková architektura systému“. Pro práci se použije varianta
bez webové ukázky a bez `MeteoStanice.Analysis`, které v práci nejsou popsány.

**Zdroj v kódu:** `MeteoStanice.Api/Program.cs`, `docker-compose.yml`, `MeteoStanice/` (firmware),
`MeteoStanice.Monitor/`, `analysis/`.

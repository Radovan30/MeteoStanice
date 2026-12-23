# Blokové schéma měřicí stanice

Senzory na sběrnici I²C, displej, tlačítko, měření napětí a úložiště stanice. Piny a adresy podle
dokumentace firmwaru (`docs/FIRMWARE_ESP32.md`).

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}, "flowchart": {"htmlLabels": true, "curve": "basis"}}}%%
flowchart LR
    subgraph BUS["I²C (SDA GPIO21, SCL GPIO22)"]
        direction TB
        SHT["SHT40<br/>adresa 0x44<br/>teplota, relativní vlhkost"]
        BMP["BMP280<br/>adresa 0x76 / 0x77<br/>atmosférický tlak"]
        SPS["SPS30<br/>adresa 0x69<br/>PM1–PM10, počty částic,<br/>typická velikost částic"]
    end
    MCU["LILYGO TTGO T-Display<br/>ESP32<br/>.NET nanoFramework"]
    SHT <--> MCU
    BMP <--> MCU
    SPS <--> MCU
    DISP["Displej ST7789 135×240<br/>(SPI: SCK 18, MOSI 19, CS 5,<br/>DC 16, RST 23, podsvícení 4)"]
    BTN["Tlačítko setup<br/>GPIO35"]
    PWR["Napájení: externí zdroj /<br/>záložní Li-ion baterie"]
    ADC["Dělič napětí ×2<br/>ADC GPIO34, napájení děliče GPIO14"]
    FL[("Interní flash<br/>konfigurace, fronta vzorků,<br/>fronta událostí")]
    WIFI["Wi-Fi<br/>klient / SoftAP 192.168.4.1"]
    MCU --> DISP
    BTN --> MCU
    PWR --> MCU
    PWR --> ADC --> MCU
    MCU <--> FL
    MCU <--> WIFI
```

**Použití v diplomové práci:** kap. 3.1.1, obrázek „Blokové schéma měřicí stanice“.

**Zdroj v kódu:** `MeteoStanice/` (firmware), `docs/FIRMWARE_ESP32.md`.

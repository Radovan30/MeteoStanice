# Provozní stavy firmwaru stanice

Start, režim měření, konfigurační (setup) režim a restart watchdogem (firmware 0.4.1).

```mermaid
%%{init: {"theme": "neutral", "themeVariables": {"fontFamily": "Arial, DejaVu Sans, sans-serif", "fontSize": "14px"}}}%%
stateDiagram-v2
    state "Start zařízení (událost DeviceStarted)" as Start
    state "Načtení konfigurace a identity z flash" as Cfg
    state "Připojení k Wi-Fi" as Wifi
    state "Pokus o synchronizaci času NTP" as Ntp
    state "Kontrola dostupnosti API, spuštění upload workeru a watchdogu" as Srv
    state "Režim měření (10s cyklus, watchdog 180 s)" as Mereni {
        state "Vzorek se neukládá (čeká se na platný čas a náběh SPS30)" as Cekani
        state "Vzorkování a uložení 10s vzorku do fronty (každých 10 s)" as Vz
        state "Chyba cyklu (výjimka zachycena)" as Err
        [*] --> Cekani
        Cekani --> Vz: platný čas a první čtení SPS30<br/>(nebo 12 cyklů bez SPS30)
        Vz --> Err: výjimka
        Err --> Vz: po 1 s další cyklus
    }
    state "Setup režim (SoftAP 192.168.4.1; měření, upload a watchdog pozastaveny)" as Setup
    state "Restart zařízení" as Reboot
    [*] --> Start
    Start --> Cfg
    Cfg --> Wifi
    Wifi --> Ntp: připojeno i nepřipojeno<br/>(Wi-Fi se obnovuje za běhu)
    Ntp --> Srv: při neúspěchu nový pokus za 60 s
    Srv --> Mereni
    Mereni --> Setup: stisk tlačítka (GPIO35)
    Setup --> Cfg: uložení konfigurace nebo<br/>opětovný stisk (bez restartu)
    Mereni --> Reboot: 180 s bez průchodu smyčky<br/>nebo 5 chyb po sobě
    Reboot --> Start
```

**Použití v diplomové práci:** kap. 4.3, obrázek „Stavový diagram firmwaru stanice“.

**Zdroj v kódu:** firmware `MeteoStanice/` (hlavní smyčka, watchdog), `docs/FIRMWARE_ESP32.md`.

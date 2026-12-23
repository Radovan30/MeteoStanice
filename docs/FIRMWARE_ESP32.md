# MeteoStanice: firmware ESP32 0.4.1

Stav zdrojového kódu k 21. 12. 2026. Dokument popisuje soubory zařazené do [projektu nanoFramework](../MeteoStanice/MeteoStanice.nfproj), nikoli všechny historické třídy v adresáři. Nejde o ověření verze nahrané na konkrétní desce.

**Stanice měří v desetisekundovém taktu.** Při dostupném API a prázdné frontě odešle pracovní vlákno zpravidla jeden vzorek, jakmile je k dispozici. Nečeká na šest vzorků. Čas přijetí na serveru proto nemusí odpovídat okamžiku měření. Desetiminutové statistiky počítá backend, nikoli ESP32.

| Identifikátor | Hodnota | Význam |
|---|---|---|
| CurrentFirmwareVersion | 0.4.1 | Aplikační verze uložená v konfiguraci a hlášená API |
| AssemblyVersion | 0.4.0.0 | Odlišný údaj v [AssemblyInfo.cs](../MeteoStanice/Properties/AssemblyInfo.cs) |
| ProtocolVersion | 2 | Verze formátu zpráv, nikoli verze firmwaru |
| Target | ESP32_GenericDisplay_REV0 | Cílová platforma nanoFramework, nikoli číslo verze runtime |

## 1. Start a hlavní smyčka

Po zapnutí [Program.Main](../MeteoStanice/Program.cs) načte nebo vytvoří konfiguraci, sestaví identitu stanice, inicializuje displej a tlačítko a vypne uložený SoftAP. Obnoví fronty z flash, vytvoří nový identifikátor běhu BootId a zařadí událost DeviceStarted. Čas této události může předcházet první synchronizaci hodin.

Následují pokusy o připojení k Wi-Fi, synchronizaci času a kontrolu dostupnosti API. Potom se spouští upload a watchdog. Neúspěšné připojení samo o sobě nebrání vstupu do měřicí smyčky. Počáteční připojování ještě watchdog hlavní smyčky nehlídá.

Diagram: [Hlavní smyčka firmwaru](diagramy/12_hlavni_smycka_firmware.md).

Diagram zachycuje běžný průchod. Výjimky a restart popisuje část 6. Vstup do setupu i samotné čekání na další cyklus jsou řízené softwarem, nejde o bezprostřední přerušení libovolného probíhajícího volání.

### Čas a podmínky uložení

- [NanoClockService](../MeteoStanice/NanoClockService.cs) používá NTP na pool.ntp.org, UDP 123. Po úspěchu plánuje další synchronizaci za 6 hodin. Po neúspěchu zkouší další pokus za 60 sekund před první synchronizací, jinak za 15 minut. Při obnovení Wi-Fi může synchronizaci vyvolat ihned.
- HasValidTime vyžaduje úspěšnou synchronizaci v tomto běhu a rok alespoň 2025. Není to test trvalé dostupnosti internetu. Po ztrátě Wi-Fi může stanice s platným časem dál vytvářet vzorky. Po restartu bez první synchronizace čte senzory, ale nové vzorky do fronty nevkládá.
- Po startu se čeká na první platné čtení SPS30, nejdéle 12 průchodů měřicí částí smyčky (přibližně dvě minuty). Poté lze ukládat i bez SPS30. Tato podmínka se po otevření znovu nevyhodnocuje jako překážka ukládání.
- [NanoRawSampleBuilder](../MeteoStanice/NanoRawSamples.cs) zarovná čas dolů na UTC hranici 00, 10, 20, 30, 40 nebo 50 sekund. SequenceNumber vzniká z tohoto času ve formátu yyyyMMddHHmmss. Shodnou sekvenci jako při posledním vytvoření přeskočí. Zmeškané časy zpětně nedopočítává.

## 2. Hardware a obsah vzorku

[BoardProfile](../MeteoStanice/BoardProfile.cs) určuje desku LILYGO TTGO T-Display ESP32 1.14, displej ST7789 (135 × 240), tlačítko GPIO35 a I²C sběrnici 1 (SDA GPIO21, SCL GPIO22).

| Zdroj | Připojení | Veličiny |
|---|---|---|
| SHT40 | I²C 0x44 | Teplota vzduchu v °C, relativní vlhkost v % |
| BMP280 | I²C 0x76 nebo 0x77 | Absolutní tlak v hPa a pomocná teplota v °C |
| SPS30 | I²C 0x69 | PM1, PM2,5, PM4 a PM10 v µg/m³, pět početních koncentrací a typická velikost částic v µm |
| Napájení | ADC GPIO34, řízení GPIO14 | Napětí ve V, příznak nízkého napětí, odhad zdroje BAT/SRC |

[Čtení senzorů](../MeteoStanice/NanoSensorReader.cs) a [ovladače](../MeteoStanice/NanoRealSensors.cs) oddělují výsledek každého senzoru. V JSON mají senzory vlastní stav. Chybějící nebo nečíselné hodnoty se přenášejí jako null, nikoli jako naměřená nula. Platné číselné hodnoty se formátují na tři desetinná místa.

[Měření napájení](../MeteoStanice/NanoPowerMonitoring.cs) průměruje čtyři čtení ADC. Práh přítomnosti baterie je 3,0 V, odhad BAT platí od 3,0 do méně než 3,7 V, práh nízkého napětí je 3,5 V. Nejde o přímou detekci USB. Příznak BAT sám nevypíná SPS30 ani nezastavuje měření.

## 3. Upload a lokální úložiště

[NanoUploadWorker](../MeteoStanice/NanoUploadWorker.cs) běží nezávisle na hlavní smyčce. Kontroluje spojení, čas dalšího pokusu a fronty. V jednom průchodu se pokusí o jednu událost. Pokud žádnou úspěšně neodeslal, přejde ke vzorkům. Za běžného provozu je přenáší rovnou z RAM.

Diagram: [Vlákno pro odesílání dat – podrobně](diagramy/13_upload_worker_podrobne.md).

| Fronta | Kapacita | Chování při zaplnění |
|---|---:|---|
| RAM vzorků | 60 vzorků, asi 10 minut | Odmítne nový vzorek a zvýší počet ztrát |
| I:\meteo.samples.queue | 4 320 vzorků, nominálně 12 hodin | Kruhová fronta přepíše nejstarší položku |
| I:\meteo.events.queue | 16 událostí | Kruhová fronta přepíše nejstarší událost |

**Výpadek API a výpadek Wi-Fi nejsou totéž.** Přesun vzorků do flash provádí až metoda TryUploadPending ve [službě vzorků](../MeteoStanice/NanoRawSamples.cs). Nejde o nezávislý minutový časovač.

| Situace | Důsledek pro data |
|---|---|
| Wi-Fi připojená, API dočasně nedostupné | Při neúspěšném přenosu se služba pokusí uložit do flash i neúplný blok. |
| Wi-Fi hlášena jako odpojená | Worker přeskočí službu vzorků včetně přesunu do flash. Při trvajícím výpadku se může naplnit RAM. |
| Obnovení spojení | Starší vzorky z flash mají přednost před novými vzorky v RAM. |
| Restart | Obnoví se čitelné flash fronty. Obsah RAM se ztratí. Neplatná hlavička může vést k vytvoření nové prázdné fronty. |

Kapacita flash tedy nezaručuje 12 hodin beze ztrát při každém druhu výpadku. Ani horní mez ztráty pěti vzorků není zaručena. [Události](../MeteoStanice/NanoDeviceEvents.cs) se na rozdíl od vzorků zapisují přímo do flash při zařazení.

## 4. Komunikace s API

[NanoUploadClient](../MeteoStanice/NanoMeasurementUpload.cs) používá HTTP POST s JSON. Při základní adrese končící na /api používá tyto cesty:

| Cesta | Obsah a identifikace |
|---|---|
| /api/samples | Identita stanice, verze, BootId běhu odesílatele, diagnostika front a pole vzorků. Vzorek identifikuje stanice a SequenceNumber. |
| /api/events | Událost s časem, závažností, kategorií, kódem, komponentou, zprávou a stabilním EventGuid. |

Opakované odeslání zachovává identitu položky. BootId v dávce po restartu označuje běh, který dávku odeslal, nikoli nutně běh, který všechny její vzorky naměřil.

- HTTP 2xx potvrzuje přenos celé dávky z pohledu ESP32. U události se před odebráním ověřuje shoda EventGuid s čelem fronty.
- HTTP 400, 413 a 422 bez rozpoznaného nesouladu protokolu klient považuje za trvalé odmítnutí. Takovou dávku nebo událost může vyřadit i bez 2xx. Vyřazení neznamená úspěšné uložení do databáze.
- Po dočasné chybě plánuje worker další pokus za 60 s. Klient má i vlastní 30s omezení opakování. Obnova Wi-Fi může plán změnit. Dohled nad Wi-Fi pracuje s prahem tří síťových selhání a prodlužuje rozestup pokusů od 60 do 600 s.

## 5. Nastavení a displej

[Konfigurace](../MeteoStanice/BootConfiguration.cs) je uložena v I:\meteo.cfg. StationGuid je trvalá identita, BootId se mění při startu. Požadavek na setup se při běžném startu neobnovuje.

1. Po zachycení stisku GPIO35 se pozastaví watchdog a vyžádá se pozastavení uploadu. Na dokončení rozběhnuté operace se čeká nejvýše 70 s.
2. Stanice odpojí Wi-Fi klienta a spustí [konfigurační portál](../MeteoStanice/NanoFrameworkProvisioningPortal.cs) s DHCP a HTTP na adrese http://192.168.4.1/. Výchozí SSID je MeteoStanice-TTGO-Setup.
3. Uložení formuláře zapíše konfiguraci. Ruční setup dál čeká na tlačítko. Během setupu nevznikají nové vzorky.
4. Další stisk ukončí portál. Program znovu načte konfiguraci a identitu, zkusí Wi-Fi, NTP a API a obnoví upload i dohled. Nejde o restart a již otevřená startovací brána SPS30 se nezavírá.

| Displej | Význam |
|---|---|
| SPS / T-- | Čekání na připravenost SPS30 / chybí platný čas |
| Q00 až Q99 | Součet čekajících vzorků v RAM a flash, bez událostí. Vyšší počty se zobrazují zkráceně. |
| Dxx | Počet vzorků odmítnutých plnou RAM od startu, má přednost před délkou fronty |
| API / -- | Chybí adresa API / dosud bez pokusu |
| H200, H201, jiné Hxxx | HTTP stav posledního přenosu, může jít i o událost |
| ERR | Neúspěch bez kladného HTTP stavového kódu |

Čas dalšího odeslání na displeji je výpočet nejbližší desetisekundové hranice. Není to garantovaný termín HTTP požadavku ani potvrzení zápisu do databáze.

## 6. Dohled a diagnostika výpadků

[NanoMainLoopWatchdog](../MeteoStanice/NanoRuntimeSupervision.cs) běží v samostatném vlákně. Každých 10 s porovná počitadlo průchodů hlavní smyčkou. Po 18 kontrolách beze změny vyvolá restart. Limit 180 s je nominální, nikoli přesný čas od posledního uloženého vzorku.

Samostatně se počítají výjimky hlavní smyčky. Po jednotlivé výjimce následuje pauza 1 s, po pěti za sebou restart. Běžné chybové výsledky senzorů nejsou automaticky výjimkami smyčky. Před restartem se watchdog pokusí zaznamenat DeviceRestarted s komponentou Watchdog a čeká nejvýše 5 s.

Watchdog neověřuje doručení vzorků ani postup uploadovacího vlákna. Pokud se zastaví celý runtime, nemusí se spustit ani dohled. Samotná mezera v databázi proto nedokazuje zamrznutí desky.

Při šetření výpadků porovnejte čas měření a čas přijetí, změny BootId, události setupu a restartu a počitadla čekajících, zahozených a odmítnutých vzorků. Rozlišujte chybějící řádek, pozdě doručený řádek a řádek s chybějící hodnotou jednoho senzoru.

## 7. Jak ověřit chování na desce

Následující scénáře jsou návrh ověření, nikoli výsledky fyzického testu:

1. Po synchronizaci a náběhu SPS30 sledujte současně čas měření a přijetí. Při prázdné frontě očekávejte běžně jednu položku na požadavek.
2. Ponechte Wi-Fi zapnutou, zastavte pouze API a po obnovení ověřte doručení starších časů v dávkách nejvýše po šesti.
3. Samostatně vyzkoušejte nedostupnou Wi-Fi déle než deset minut. Sledujte počty v RAM a flash a případný údaj Dxx.
4. Po potvrzeném zápisu do flash restartujte testovací stanici. Zkontrolujte obnovu front, nový BootId a zachování původních časů vzorků a EventGuid.
5. Vstupte do setupu, uložte nastavení a vraťte se tlačítkem. Ověřte mezeru v měření bez změny BootId.

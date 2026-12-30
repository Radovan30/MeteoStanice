# MeteoStanice.Web – ukázková webová aplikace

Blazor Server (.NET 10) nad `MeteoStanice.Api`. Slouží jako ukázka mimo diplomovou práci. Web čte data přes API a SignalR hub `/hubs/meteo`. Záznamy se spravují na stránce **Deník zásahů**.

## Deník zásahů

Na stránce `/denik` jsou všechny záznamy od nejnovějších. Lze hledat v textu, filtrovat podle činnosti a stanice, přidávat, upravovat i mazat záznamy. Výběr stanice zahrnuje i společné zápisy. Časy odpovídají nastavení `Web:TimeZone`. Bez konce se uloží bod v čase, volba **Zásah stále probíhá** ponechá konec otevřený. Smazání vyžaduje potvrzení.

Pro správu deníku aktualizujte API i web. Běžné zápisy používají `X-Journal-Password` na `POST /api/annotations/journal` (pro otevřený konec `?ongoing=true`) a na `PUT` a `DELETE /api/annotations/journal/{id}?version=…`. Heslo nastavte v API pomocí `Journal:Password` v lokálním `appsettings.Local.json` nebo proměnné prostředí `Journal__Password`. Docker Compose přebírá `METEO_JOURNAL_PASSWORD` z prostředí nebo z lokálního souboru `.env`. Bez hesla je správa běžných zápisů vypnutá. Platí společný limit 10 pokusů za minutu. Používejte HTTPS a silné heslo.

Vytvoření, změna i smazání referenční anomálie vyžadují administrátorský klíč API (`AdminApi__ApiKey`, hlavička `X-Admin-Key` na `/api/annotations`). Při úpravě i mazání web posílá čas poslední změny nebo vytvoření jako `version`. Při konfliktu obnovte seznam a zkontrolujte aktuální záznam.

## Deník zásahů ve Vyhodnocení

Po výpočtu zapněte **Zobrazit deník zásahů**. Zde se záznamy pouze zobrazují. Číslované značky v obou grafech odpovídají seznamu pod hlavním grafem. Kolokaci označuje jen začátek a případný konec v zobrazeném období. Kliknutím na zápis přiblížíte čas zásahu. **Obnovit deník** načte zápisy bez přepočtu detekcí.

## Stránky

| Stránka | Adresa | Co ukazuje |
| Deník zásahů | `/denik` | Přehled a správa zápisů pro všechny stanice. |
|---|---|---|
| Monitoring | `/` | Karty aktivních stanic jako v Monitoru: PM1, PM2,5, PM4, PM10 se štítkem úrovně, teplota, vlhkost a tlak přepočtený na hladinu moře. Dále stav stanice (V POŘÁDKU / VAROVÁNÍ / CHYBA / NEMĚŘÍ) se seznamem problémů, čas posledního 10s vzorku a 10min průměru a napájení. |
| Průběh měření | `/prubeh` | Grafy PM1–PM10, teploty, vlhkosti a tlaku za 1, 2, 8, 12 nebo 24 h. Vybrané stanice jsou v jednom grafu, u PM je vyznačený vrchol (maximum). Přímý odkaz na jednu stanici: `/prubeh?stanice=<kód>`. |
| Vyhodnocení období | `/vyhodnoceni` | Zvolte období (nejvýše 31 dní), stanice a model PM2,5. Tlačítko Vyhodnotit spustí `GET /api/analysis` s volbou modelu pro daný výpočet. Zobrazí se souhrn po stanicích, filtr podle typu události a graf PM2,5 s vyznačenými úseky a vrcholy. Kliknutím na událost se graf přiblíží na její úsek. |

## Vyhodnocení všech veličin

Stránka Vyhodnocení má přepínač **Souhrn | PM1 | PM2,5 | PM4 | PM10 | Teplota | Vlhkost | Tlak**.

- **Souhrn** ukazuje stav stanic (úplnost, výpadky, podpětí, běh na baterii, chyby čtení SHT40/BMP280/SPS30, pořadí frakcí PM, příznaky z agregace, výsledky zvoleného modelu), tabulku D1–D4 podle veličin a události PM2,5, meteorologických veličin a celé stanice.
- **Veličina** ukazuje D1–D4 po stanicích, graf veličiny s vyznačenými úseky (u PM i vrcholy), události této veličiny, chyby senzoru, který ji měří, a příznaky z agregace.
- D3 porovnává nejméně tři stanice umístěné vedle sebe. Dostupnost se posuzuje pro každou veličinu zvlášť podle souběžných platných měření. Pomlčka v tabulce značí, že chyběla data pro vyhodnocení. Nula znamená, že detektor proběhl a žádnou odchylku nenašel.
- **D5 · CUSUM** je v souhrnu a u PM2,5 pro všechny volby modelu. Vyberte tři společně umístěné stanice. Z první poloviny hodinové řady v rámci výběru se pro každou stanici odhadne obvyklý vztah k ostatním dvěma. Je třeba mít alespoň dvě platné hodiny v tréninku. Druhá polovina ukazuje součty C+ a C− a alarmy při překročení mezí ±5. Hodina bez porovnání přeruší alarmový úsek. Časy označují začátky hodin. Alarm je podnět k prověření změny poměru stanic, sám o sobě nedokládá závadu.
- **Model PM2,5** nabízí rozhodovací strom s učitelem (předvolba `tree`), Isolation Forest bez učitele (`iforest`) nebo kombinaci (`hybrid`). Po změně modelu klikněte znovu na Vyhodnotit. Strom navrhuje typ změny, Isolation Forest zobrazuje skóre D6. V kombinaci vidíte i shodu modelů. Oba potřebují výsledek porovnání D3 pro PM2,5 a další vstupní hodnoty v celých desetiminutových intervalech uvnitř výběru. Při výběru jedné nebo dvou stanic zůstávají dostupné D1, D2, D4 a kontroly provozu.
- Tříhodinový přesah na obou stranách období poskytuje kontext pro detektory. Do souhrnů se počítají jen vzorky od začátku období do jeho konce bez posledního okamžiku. U výpadků se započítá jen část uvnitř období.
- Podpětí se používá při určování poruch částicového senzoru SPS30. Anotace se používají pouze pro veličiny vyjmenované v `AffectedChannels`. Prázdný seznam platí pro všechny veličiny.
- Parametry D1–D4 pro jiné veličiny než PM2,5 jsou odvozené z exportu dat skriptem `analysis/ukazka_web/parametry_velicin.py` (výstup `analysis/vysledky_20261223_veliciny`). Jsou jen pro tuto ukázku, v diplomové práci nejsou.
- Grafy na stránce Vyhodnocení ukazují hodnoty tak, jak je vyhodnocuje backend: PM bez korekce SPS30 a tlak na stanici (ne přepočtený na hladinu moře).
- Uložené příznaky z `MeteoStanice.Quality` (kontrola 10min průměrů při agregaci) se zobrazují zvlášť pro aktivní stanice zahrnuté do výsledku.

### Ověření výpočtu

Z kořene repozitáře spusťte `dotnet test MeteoStanice.Analysis.Tests`. Základní testy používají syntetická měření a uložená referenční skóre z Pythonu. Pro úplné srovnání s výsledky z 20. 12. 2026 nastavte před spuštěním v PowerShellu `$env:METEO_TEST_DATA` na cestu ke složce exportu s tabulkami `Stations` a `SensorsSample` ve formátu CSV. Bez této proměnné xUnit označí testy vyžadující export jako přeskočené.

## Spuštění

1. Spusťte `MeteoStanice.Api` (výchozí adresa `http://localhost:5181/`, v Dockeru `http://<server>:5080/`).
2. Adresu API nastavte v `appsettings.json` pod `Web:ApiBaseUrl` nebo v proměnné prostředí `Web__ApiBaseUrl`.
3. Spusťte `MeteoStanice.Web` (profil `http`, adresa `http://localhost:5231`).

Vyhodnocení období potřebuje v API projekt `MeteoStanice.Analysis` a endpoint `GET /api/analysis`. Graf vyhodnocení u období nad 48 h používá endpoint `GET /api/measurements/{stationGuid}?from&to` (10min agregáty), který je v API nově doplněný.

## Docker

Příkazy spouštějte z kořene repozitáře. Při sestavení web potřebuje také projekt `MeteoStanice.Contracts`.

### Samostatný web pro existující API

```sh
docker build -f MeteoStanice.Web/Dockerfile -t meteostanice-web:latest .
docker run -d --name meteostanice-web --restart unless-stopped -p 5081:8080 -e Web__ApiBaseUrl=http://192.168.0.102:32778/ meteostanice-web:latest
```

V příkladu je adresa NAS z konfigurace stanic. Nastavte ji podle adresy API dostupné z kontejneru, bez části `/api` na konci. `localhost` uvnitř kontejneru označuje samotný web. Pokud jsou oba kontejnery ve stejné uživatelské síti Dockeru, lze použít například `http://meteostanice-api:8080/`. Stejnou adresu web používá pro REST i SignalR.

Pro přenos na NAS vytvořte složku `artifacts` a spusťte `docker save -o artifacts/meteostanice-web.tar meteostanice-web:latest`. V Synology Container Manageru importujte obraz ze souboru, nastavte mapování TCP portu 5081 na 8080 a proměnnou `Web__ApiBaseUrl`. Web otevřete na `http://<adresa-NAS>:5081/`. Při použití reverzní proxy povolte WebSockety pro Blazor Server.

### Celá sestava pro místní vývoj

```sh
docker compose up -d --build
```

Compose spustí web na [http://localhost:5081](http://localhost:5081), API na [http://localhost:5080](http://localhost:5080) a vlastní PostgreSQL. Web se v síti Compose připojí k `http://api:8080/`. Hostitelský port webu lze změnit proměnnou `METEO_WEB_PORT` a adresu API proměnnou `METEO_WEB_API_URL`. Pro spuštění pouze webu s již dostupným API nastavte `METEO_WEB_API_URL` a použijte `docker compose up -d --build --no-deps web`.

## Jak se data obnovují

- Výběr stanic na Monitoringu zachovává šířku karet podle dostupného prostoru. Tlačítko **Vše** vrátí všechny stanice.
- Na stránce Průběh měření změna stanice nebo délky období přeruší předchozí načítání. Grafy se obnoví společně po načtení všech vybraných stanic.
- Běžící vyhodnocení lze zastavit tlačítkem **Zrušit výpočet**. Změna období, stanic nebo odchod ze stránky také zruší probíhající požadavek.
- Poslední 10s vzorky se načítají každých `LivePollSeconds` (10 s) z `/api/samples/latest`. API nemá notifikaci o 10s vzorcích, proto se dotazuje periodicky. Jde o jeden dotaz na stanici přes index.
- 10min průměry přicházejí živě přes SignalR (`measurementReceived`). Záložně se načítají každých 5 min.
- Události firmwaru se načítají každou minutu (`/api/events/{guid}/recent`).
- Jedno spojení na API sdílejí všechny otevřené prohlížeče (`Services/LiveUpdates.cs`).

## Grafy

Na stránkách **Průběh měření** a **Vyhodnocení období** vyberete časový úsek tažením v grafu. Přiblížení lze změnit také tlačítky + a − nebo přes Ctrl a kolečko myši. Šipky posunou výřez o polovinu jeho délky. Ikona vpravo nahoře zvětší graf přes okno prohlížeče, klávesa Esc ho vrátí zpět.

Grafy na jedné stránce sdílejí časovou osu. V Průběhu měření se po dobu přiblížení pozastaví živá obnova. Tlačítko **Celé období** znovu načte aktuální data. Ve Vyhodnocení klikněte na řádek události pro přesun na příslušný úsek. U přehledu delšího než 48 hodin se při přiblížení na nejvýše 48 hodin načtou desetisekundové vzorky výřezu. Vyhodnocení se tím nespouští znovu.

Grafy kreslí [Chart.js](https://www.chartjs.org/) 4 s pluginem [chartjs-plugin-annotation](https://www.chartjs.org/chartjs-plugin-annotation/) (vyznačené úseky, prahy, vrcholy) a adaptérem `chartjs-adapter-date-fns` pro časovou osu. Knihovny jsou uložené v `wwwroot/lib/chartjs` (verze a licence MIT tamtéž), takže web nepotřebuje přístup na CDN.

Napojení na Blazor je vlastní a malé: JS modul `wwwroot/js/charts.js` a komponenta `Components/Charts/TimeChart.razor`, která dostává popis grafu `ChartSpec` (řady, úseky, vrcholy, vodorovné čáry). Obal pax.BlazorChartJs se nepoužívá, protože nepodporuje plugin anotací.

## Rozdíly proti aplikaci Monitor

- Hodnocení stavu stanice je zjednodušené (`Services/StationHealth.cs`): aktuálnost dat, stav posledního 10min intervalu, stav senzorů v 10s vzorku, baterie a chyby firmwaru za poslední hodinu. Příznaky kvality agregátů ani časově omezené události se nevyhodnocují.
- Web nemá zvukový alarm ani režim widgetu.
- PM jsou stejně jako v Monitoru včetně korekce SPS30 stanice. Tlak se přepočítává na hladinu moře barometrickou rovnicí s výškou `PressureAltitudeMeters`.

## Nastavení (`Web` v appsettings.json)

| Klíč | Výchozí | Význam |
|---|---|---|
| `ApiBaseUrl` | `http://localhost:5181/` | adresa API |
| `LivePollSeconds` | 10 | interval načítání 10s vzorků |
| `LiveMaxAgeSeconds` | 120 | starší 10s vzorek se nezobrazuje jako aktuální |
| `LiveOfflineAfterSeconds` | 300 | bez 10s vzorku déle → varování |
| `AggregateOfflineMinutes` | 25 | bez 10s vzorku i 10min průměru déle → NEMĚŘÍ |
| `RecentEventMinutes` | 60 | jak staré chyby firmwaru ovlivňují stav |
| `PressureAltitudeMeters` | 242 | nadmořská výška pro přepočet tlaku |
| `HumidityWarningHigh` | 85 | od této vlhkosti se zobrazí upozornění u ukazatele |
| `TimeZone` | `Europe/Prague` | časové pásmo zobrazení |
| `StationColors`, `Pollutants` | jako Monitor | barvy stanic, prahy a barvy PM |

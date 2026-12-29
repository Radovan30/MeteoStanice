-- PostgreSQL 17 / pgAdmin, databáze meteostanice_v2. Spouštějte celý soubor.
-- Nejdříve ponechte zapsat := false a zkontrolujte záložku Messages (Zprávy).
-- Pro uložení změňte níže false na true a spusťte celý soubor znovu.
-- Jediný blok DO je atomický. Při chybě se neuloží ani částečné změny.
-- Časy jsou místní (Europe/Prague). Všechny nové zápisy jsou pouze kontext.

DO $denik$
DECLARE
    zapsat boolean := false;
    r record;
    puvodni public."StationAnnotations"%ROWTYPE;
    stanice uuid;
    zacatek timestamptz;
    konec timestamptz;
    pridano int := 0;
    upraveno int := 0;
BEGIN
    IF current_database() <> 'meteostanice_v2' THEN
        RAISE EXCEPTION 'Očekávána databáze meteostanice_v2, otevřena %.', current_database();
    END IF;
    IF zapsat THEN
        LOCK TABLE public."StationAnnotations" IN SHARE ROW EXCLUSIVE MODE NOWAIT;
        RAISE NOTICE 'UKLÁDÁM změny deníku.';
    ELSE
        RAISE NOTICE 'NÁHLED. Do databáze se nic nezapíše.';
    END IF;

    -- Pět oprav. Kontrola původních údajů chrání novější ruční úpravy.
    -- U výpadků označujeme první až poslední chybějící desetisekundový vzorek.
    FOR r IN SELECT * FROM (VALUES
      ('8cb797e8-e938-46d5-97c3-1a9fd004a1eb', NULL, 'Colocation', false,
       '2026-11-18 20:40:00', NULL, '2026-11-18 20:40:00', NULL,
       'Stanice 001–003 vedle sebe, Poruba. Doplnit vzdálenost, výšku nasávání, kryt.',
       'Stanice 001–003 jsou umístěny vedle sebe na vnější straně okna v přízemí budovy v Ostravě-Porubě, přibližně 3 m nad terénem. Mezi okraji sousedních lamelových radiačních krytů je vzdálenost 10 cm. Stanice jsou ve stínu. Krátký přesun stanice 001 dovnitř dne 12. 12. je zaznamenán samostatně.'),

      ('103dec4e-5a4e-46ce-8115-df602168b630', NULL, 'NetworkIntervention', true,
       '2026-11-24 05:20:00', '2026-11-24 06:37:00', '2026-11-24 05:20:00', '2026-11-24 06:37:00',
       'Databáze a API nedostupné. 001 a 003 se zasekly, 002 ukládala do fronty a data doposlala.',
       'Během výpadku databáze a API přestaly stanice 001 a 003 vzorkovat. Stanice 002 uchovala ve frontě 409 vzorků a po obnovení spojení je doručila se zpožděním až 68 minut. Během doposílání chybělo v časové řadě 12 očekávaných vzorků. Interval zahrnuje i obnovu vzorkování stanic.'),

      ('1b0a841e-dc75-44c0-bc12-a42a41b37b85', '001', 'SensorFault', true,
       '2026-12-12 06:15:10', '2026-12-12 18:28:20', '2026-12-12 06:15:10', '2026-12-12 18:37:40',
       'SHT40, BMP280 i SPS30 současně hlásily chybu (CRC, CommunicationFailed, NotDetected); stanice dál vzorkovala bez hodnot. Předcházela RH 86–88 %, pravděpodobně vlhkost v konektorech. Obnoveno ručním restartem.',
       'Chyby komunikace se senzory SHT40, BMP280 a SPS30 na společné sběrnici I²C. Před poruchou byla relativní vlhkost 86–88 %. Přesná příčina nebyla potvrzena. Po zahájení ručních restartů v 18:28 hlásily všechny tři senzory chybu ještě v šesti vzorcích od 18:33:00 do 18:33:50. První vzorek se všemi senzory ve stavu OK pochází z 18:37:40.'),

      ('d4d5b994-ffa9-4577-a61d-d0798d6ac397', '001', 'Other', true,
       '2026-12-18 02:27:50', '2026-12-18 02:53:21', '2026-12-18 02:28:00', '2026-12-18 02:54:00',
       'Stanice 001 a 003 přestaly ve stejnou chvíli vzorkovat, 002 bez přerušení, server dostupný. Obnoveno ručním restartem.',
       'Výpadek vzorkování stanice 001 s firmwarem 0.4.1 a softwarovým watchdogem. Ve stejné době se zastavila i stanice 003. Stanice 002 měřila dál a server byl dostupný. Poslední vzorek před výpadkem ve 02:27:50, spuštění po ručním restartu ve 02:53:21, první nový vzorek ve 02:54:10.'),

      ('51e8f2d6-0bb0-4bc5-9c51-e14387b78b39', '003', 'Other', true,
       '2026-12-18 02:27:40', '2026-12-18 02:52:44', '2026-12-18 02:27:50', '2026-12-18 02:53:20',
       'Stanice 001 a 003 přestaly ve stejnou chvíli vzorkovat, 002 bez přerušení, server dostupný. Obnoveno ručním restartem.',
       'Výpadek vzorkování stanice 003 s firmwarem 0.4.0. Ve stejné době se zastavila i stanice 001. Stanice 002 měřila dál a server byl dostupný. Poslední vzorek před výpadkem ve 02:27:40, spuštění po ručním restartu ve 02:52:44, první nový vzorek ve 02:53:30.')
    ) AS opravy(id, kod, kategorie, anomalie, stare_od, stare_do, nove_od, nove_do, stary_popis, novy_popis)
    LOOP
        SELECT * INTO STRICT puvodni FROM public."StationAnnotations" WHERE "Id" = r.id::uuid;
        stanice := NULL;
        IF r.kod IS NOT NULL THEN
            SELECT "Id" INTO STRICT stanice FROM public."Stations" WHERE "StationCode" = 'meteostanice-' || r.kod;
        END IF;
        zacatek := r.nove_od::timestamp AT TIME ZONE 'Europe/Prague';
        konec := r.nove_do::timestamp AT TIME ZONE 'Europe/Prague';
        IF puvodni."StationId" IS DISTINCT FROM stanice OR puvodni."Category" <> r.kategorie
           OR puvodni."IsAnomaly" <> r.anomalie THEN
            RAISE EXCEPTION 'Nesouhlasí stanice, kategorie nebo označení anomálie u %.', r.id;
        END IF;
        IF puvodni."StartsAt" = zacatek AND puvodni."EndsAt" IS NOT DISTINCT FROM konec
           AND puvodni."Description" = r.novy_popis THEN
            CONTINUE;
        END IF;
        IF puvodni."Description" IS DISTINCT FROM r.stary_popis OR puvodni."UpdatedAt" IS NOT NULL
           OR puvodni."StartsAt" IS DISTINCT FROM (r.stare_od::timestamp AT TIME ZONE 'Europe/Prague')
           OR puvodni."EndsAt" IS DISTINCT FROM (r.stare_do::timestamp AT TIME ZONE 'Europe/Prague') THEN
            RAISE EXCEPTION 'Záznam % (%) byl mezitím změněn. Zkontrolujte jej před opravou.', puvodni."Title", r.id;
        END IF;
        RAISE NOTICE 'UPRAVIT | % | % až % | %', puvodni."Title", r.nove_od, coalesce(r.nove_do, 'dosud'), r.novy_popis;
        IF zapsat THEN
            UPDATE public."StationAnnotations"
            SET "StartsAt" = zacatek, "EndsAt" = konec, "Description" = r.novy_popis, "UpdatedAt" = now()
            WHERE "Id" = puvodni."Id";
        END IF;
        upraveno := upraveno + 1;
    END LOOP;

    -- Osm poznámek. Podpětí už Python vyhodnocuje z BatteryVoltage.
    -- Časy podpětí odpovídají analytickým oknům včetně 60 s po posledním nízkém vzorku.
    -- Společné zvýšení PM je pozorování, příčina nebyla potvrzena.
    FOR r IN SELECT * FROM (VALUES
      ('091d18f9-1512-4263-ab1e-9cb43b658381', '001', '2026-11-19 07:46:50', '2026-11-19 07:54:00',
       'PowerIntervention', 'Podpětí článku a zkreslení hodnot SPS30', 'Pm1,Pm25,Pm4,Pm10',
       'Napětí článku kleslo až na 3,045 V. SPS30 vykázal PM2,5 až 2 292 µg/m³, zatímco u ostatních stanic hodnoty nepřesáhly 3,2 µg/m³. Interval zahrnuje i 60 s po posledním vzorku pod 3,2 V.'),
      ('e316dec3-78fc-4645-8ab0-aecd52522757', NULL, '2026-11-30 17:38:20', '2026-11-30 18:57:10',
       'EnvironmentalEvent', 'Společný nárůst koncentrací PM2,5', 'Pm25',
       'Zvýšené hodnoty u všech tří stanic. Maxima PM2,5 u stanic 001, 002 a 003 dosáhla postupně 370, 629 a 338 µg/m³. Příčina nebyla potvrzena.'),
      ('dfc570dc-1016-4486-a825-114b3136dceb', NULL, '2026-12-11 20:21:30', '2026-12-11 20:26:50',
       'EnvironmentalEvent', 'Výrazný společný nárůst koncentrací PM2,5', 'Pm25',
       'Všechny tři stanice vykázaly PM2,5 nad 1 000 µg/m³. Nejvyšší údaj byl 1 313 µg/m³ u stanice 003. Hodnoty přesahují měřicí rozsah senzoru. Příčina nebyla potvrzena.'),
      ('cc99137e-c9a2-4f18-b191-479bca556baf', '001', '2026-12-12 18:37:40', '2026-12-12 18:37:40',
       'FirmwareUpdate', 'První doložený vzorek s firmwarem 0.4.1', '',
       'Podle SampleUploadBatches byl poslední vzorek s verzí 0.4.0 zaznamenán v 18:33:50 a první s verzí 0.4.1 v 18:37:40. Přesný čas instalace není znám.'),
      ('ff211f4c-8287-4100-9b12-d94f44f251cc', '001', '2026-12-15 13:54:30', '2026-12-15 16:45:40',
       'PowerIntervention', 'Podpětí článku a zkreslení hodnot SPS30', 'Pm1,Pm25,Pm4,Pm10',
       'Při výpadku napájení kleslo napětí článku pod 3,2 V. SPS30 vykázal PM2,5 až 25 232 µg/m³. Interval zahrnuje i 60 s po posledním vzorku pod 3,2 V.'),
      ('415d2b29-5b7e-471d-acda-56f28054bcd9', '002', '2026-12-15 15:31:00', '2026-12-15 18:41:20',
       'PowerIntervention', 'Podpětí článku a zkreslení hodnot SPS30', 'Pm1,Pm25,Pm4,Pm10',
       'Při výpadku napájení kleslo napětí článku pod 3,2 V. SPS30 vykázal PM2,5 až 9 311 µg/m³. Sloučený interval zahrnuje i mezery měření a 60 s po posledním vzorku pod 3,2 V.'),
      ('996e6d4c-552e-4c52-a81d-eb717c1e50ca', '003', '2026-12-15 16:36:00', '2026-12-15 18:20:50',
       'PowerIntervention', 'Podpětí článku a zkreslení hodnot SPS30', 'Pm1,Pm25,Pm4,Pm10',
       'Při výpadku napájení kleslo napětí článku pod 3,2 V. SPS30 vykázal PM2,5 až 22 808 µg/m³. Sloučený interval zahrnuje i mezery měření a 60 s po posledním vzorku pod 3,2 V.'),
      ('ce150437-a620-4f51-a32e-3abdf006d161', '003', '2026-12-15 19:44:20', '2026-12-15 19:46:10',
       'PowerIntervention', 'Opakované podpětí článku a zkreslení hodnot SPS30', 'Pm1,Pm25,Pm4,Pm10',
       'Po obnovení vzorkování při výpadku napájení kleslo napětí článku opět pod 3,2 V. SPS30 vykázal PM2,5 až 22 119 µg/m³. Interval zahrnuje i 60 s po posledním vzorku pod 3,2 V.')
    ) AS nove(id, kod, cas_od, cas_do, kategorie, nazev, kanaly, popis)
    LOOP
        stanice := NULL;
        IF r.kod IS NOT NULL THEN
            SELECT "Id" INTO STRICT stanice FROM public."Stations" WHERE "StationCode" = 'meteostanice-' || r.kod;
        END IF;
        zacatek := r.cas_od::timestamp AT TIME ZONE 'Europe/Prague';
        konec := r.cas_do::timestamp AT TIME ZONE 'Europe/Prague';
        IF EXISTS (SELECT 1 FROM public."StationAnnotations" a WHERE a."Id" = r.id::uuid
                   OR (a."StationId" IS NOT DISTINCT FROM stanice AND a."Category" = r.kategorie
                       AND a."StartsAt" = zacatek)) THEN
            RAISE NOTICE 'PŘESKOČENO | již existuje | % | % | %', coalesce(r.kod, 'všechny'), r.cas_od, r.nazev;
            CONTINUE;
        END IF;
        RAISE NOTICE 'PŘIDAT | % | % až % | % | %', coalesce(r.kod, 'všechny'), r.cas_od, r.cas_do, r.nazev, r.popis;
        IF zapsat THEN
            INSERT INTO public."StationAnnotations"
                ("Id", "StationId", "StartsAt", "EndsAt", "Category", "Title", "Description",
                 "AffectedChannels", "IsAnomaly", "Author", "CreatedAt", "UpdatedAt")
            VALUES
                (r.id::uuid, stanice, zacatek, konec, r.kategorie, r.nazev, r.popis,
                 r.kanaly, false, 'RN', now(), NULL);
        END IF;
        pridano := pridano + 1;
    END LOOP;
    RAISE NOTICE '% | nové zápisy % | opravy %', CASE WHEN zapsat THEN 'ZÁPIS' ELSE 'NÁHLED' END, pridano, upraveno;
END
$denik$;

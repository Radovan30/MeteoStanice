## 4.2 Implementace datové vrstvy

Datový model je definován v projektu *MeteoStanice.Data* prostřednictvím tříd entit a databázového kontextu *MeteoDbContext*. Relační databázi PostgreSQL spravuje aplikace pomocí Entity Framework Core. Při spuštění API zjistí, které migrace dosud nebyly v cílové databázi provedeny, a aplikuje je. V popisované verzi projektu je definováno jedenáct migrací od *InitialCreate* po *AddUploadDiagnosticsAndAnnotations*. Výsledný model zahrnuje deset aplikačních tabulek. Časové značky jsou ukládány v UTC pomocí databázového typu *timestamp with time zone*. Vazby mezi tabulkami znázorňují obrázky 21 a 22. Přehled sloupců je uveden v příloze A.

Ústřední tabulkou modelu je *Stations*. Každá stanice má interní primární klíč *Id* typu UUID, na který odkazují cizí klíče *StationId* v souvisejících tabulkách. Od interního klíče se liší identifikátor *StationGuid*, který stanice předává při komunikaci s API. Samostatné unikátní indexy zajišťují jedinečnost hodnot *StationGuid* a *StationCode*. Pro hardwarový identifikátor *HardwareId* platí jedinečnost pouze pro neprázdné řetězce. U stanice se dále eviduje například umístění, verze firmwaru, verze komunikačního protokolu a procentní korekce hodnot senzoru SPS30.

Sloupec *LastSeenAt* vyjadřuje čas, kdy server přijal nový vzorek nebo novou provozní událost. Opakované přijetí již uloženého záznamu tuto hodnotu neposouvá. Při dodatečném přenosu dat z fronty proto může být čas *LastSeenAt* výrazně pozdější než čas posledního měření. Pro určení okamžiku posledního měření je rozhodující nejvyšší hodnota *MeasuredAt* mezi vzorky dané stanice.

Tabulka *SensorSamples* uchovává jednotlivé desetisekundové vzorky popsané v kapitole 3.2.2. Vedle naměřených veličin obsahuje stavy senzorů, údaje o napájení a informace o opakovaném příjmu vzorku. Firmware odvozuje pořadové číslo *SequenceNumber* z času vzorku v UTC ve formátu *yyyyMMddHHmmss*. Číslování tak není závislé na stavu čítače v operační paměti stanice. Unikátní index nad dvojicí *(StationId, SequenceNumber)* umožňuje uložit vzorky několika stanic se stejnou časovou značkou a současně zabraňuje opakovanému uložení téhož vzorku jedné stanice.

Průběh přenosu je evidován odděleně od naměřených hodnot. Pro každou zpracovanou dávku vzniká v tabulce *SampleUploadBatches* záznam s časem příjmu a počty přijatých, nově uložených, duplicitních a odmítnutých vzorků. Podle dostupnosti údajů se ukládá také maximální zpoždění vzorků, identifikátor běhu firmwaru *BootId*, počet čekajících vzorků a počty vzorků vyřazených z front v operační paměti a ve flash. Záznam o dávce může vzniknout i tehdy, když dávka obsahuje pouze duplicity.

Serverová část vytváří ze vzorků každé stanice desetiminutové agregáty v tabulce *Measurements*. Do výpočtu vstupují vzorky od začátku intervalu včetně až po jeho konec bez tohoto mezního okamžiku. Například vzorek z 10:10:00 již patří do intervalu začínajícího v 10:10:00. Čas *MeasuredAt* agregátu i jeho pořadové číslo se naopak odvozují od konce intervalu. Pokud stanice za celý interval neposkytla žádný vzorek, prázdný agregát se nevytváří. Příslušnost vzorků k agregátu se určuje podle stanice a času, nikoli přímým cizím klíčem mezi oběma tabulkami.

Agregát obsahuje aritmetické průměry, u vybraných veličin také minima, maxima a směrodatné odchylky, dále počty vzorků, výsledky čtení jednotlivých senzorů vyjádřené počty a souhrnný stav intervalu. Také v tabulce *Measurements* je jedinečná dvojice *(StationId, SequenceNumber)*. Při dodatečném příjmu vzorků může server již uzavřený interval přepočítat. Aktualizaci agregátu a nahrazení jeho příznaků kvality provádí v jedné transakci. Periodická úloha i přepočet vyvolaný příjmem dat používají stejný transakční zámek PostgreSQL (*pg_advisory_xact_lock*). Protože je klíč zámku společný, probíhají tyto přepočty postupně i pro různé stanice.

Tabulka *DeviceEvents* uchovává provozní a diagnostické události včetně času vzniku, závažnosti, kategorie, strojově čitelného kódu a textového popisu. Opakovanému uložení události brání unikátní index nad dvojicí *(StationId, EventGuid)*. Tabulka *StationSettings* umožňuje evidovat nejvýše jeden záznam nastavení na stanici. V popisované verzi si firmware konfiguraci načítá z vlastní paměti flash.

Tabulka *StationAnnotations* slouží k ruční evidenci zásahů, změn podmínek měření a známých anomálií. Vazba na stanici je nepovinná, takže lze zaznamenat také událost společnou více stanicím. U anotace lze uvést časové vymezení, kategorii, popis, dotčené měřicí kanály a příznak anomálie.

Obrázek 21 zachycuje pouze tabulky a sloupce podstatné pro sběr, přenos a interpretaci dat. Tabulka *StationSettings* není zobrazena, protože její volitelný údaj o intervalu měření využívá desktopový monitor mimo samotný proces ukládání a agregace vzorků. Spojnice vyjadřují vazby prostřednictvím cizích klíčů, nikoli směr toku dat. Značka U1 označuje sloupce, které v dané tabulce společně tvoří jeden unikátní index.

Diagram: [Přehled – stanice, vzorky, agregáty a události](diagramy/04_databaze.md#přehled-stanice-vzorky-agregáty-a-události-diplomová-práce-kap-42)

*Obrázek 21: Zjednodušený entitně-relační diagram evidence stanic, vzorků, agregátů, přenosů, událostí a anotací. Zdroj: vlastní zpracování.*

Výsledky pravidlových kontrol agregovaných měření jsou uloženy v tabulce *MeasurementQualityFlags*. Každý příznak odkazuje na konkrétní agregát v tabulce *Measurements*, měřicí kanál z číselníku *SensorChannels* a kontrolu z číselníku *QualityChecks*. Unikátní index nad trojicí *(MeasurementId, SensorChannelId, QualityCheckId)* umožňuje pro daný agregát a kanál uložit nejvýše jeden příznak téže kontroly. Jeden agregát tak může mít vedle souhrnného stavu několik různých příznaků kvality, případně žádný. Pravidla kontrol jsou popsána v kapitole 4.7.

Diagram: [Příznaky kvality](diagramy/04_databaze.md#příznaky-kvality-diplomová-práce-kap-42)

*Obrázek 22: Vazby příznaků kvality na agregovaná měření, měřicí kanály a kontroly. Zobrazeny jsou vybrané sloupce. Zdroj: vlastní zpracování.*

Od těchto databázových příznaků je třeba odlišit výsledky samostatné analýzy anomálií v jazyce Python. Metody D1 až D7 pracují s exporty surových vzorků, údajů o stanicích a provozních událostí. Pro vyhodnocení detekce lze využít také export ručně pořízených anotací. Výsledky analýzy se ukládají do souborů odděleně od příznaků vytvářených serverovou částí.

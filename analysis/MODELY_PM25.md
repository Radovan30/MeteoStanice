# Porovnání modelů PM2,5 pro zpětnou analýzu

Toto porovnání používá původní Isolation Forest z 22. 12. 2026. [Nový trénink obou modelů a jeho metriky](TRENOVANI.md) se ukládají do samostatné složky každého běhu.

## Použití na webu

V nabídce Vyhodnocení zvolte období, tři souběžně měřící stanice a model. Před spuštěním výpočtu lze v nabídce Model PM2,5 zvolit přednastavený rozhodovací strom, Isolation Forest nebo oba modely. Volba se posílá s každým požadavkem a neovlivní ostatní uživatele. Oba modely používají mezistaniční srovnání. Přepnutí modelu neovlivní příjem vzorků, příznaky agregátů ani deník.

| Parametr GET /api/analysis | Chování |
|---|---|
| model=iforest | Původní skóre a příznaky D6 bez návrhu typu z modelu. |
| model=tree nebo parametr vynechán | Pouze rozhodovací strom, návrhy typu jsou v modelFindings. Skóre D6 se nepočítá. |
| model=hybrid | Oba výpočty. V modelFindings je sjednocení podle stanice a začátku intervalu. Jeden interval může označit jeden nebo oba modely. |

Ve všech režimech zůstávají pravidlové kontroly nezávislé. Původní typy událostí určují pravidla, která zohledňují i další veličiny a obsah deníku. Návrh stromu se zobrazuje v samostatné tabulce. Při hlášení D6 bez dostatečné podpory stromu se ponechá neurčený typ. Skóre IF se s podílem v listu nesčítá. Jde o dvě odlišné veličiny.

## Učení a test

Původní iforest_v1/provozni byl natrénován na starších řadách do 20. 12. 2026 a nezměnil se. Jeho klasifikace vychází z ONNX, práh je přibližně 0,652235. Nový strom pm25_tree_v1 má hloubku nejvýše 8, minimálně 8 řádků v listu a 115 uzlů. K šesti vstupům D6 používá maximum PM2,5, rozdíl maxima a mediánu a medián absolutních změn sousedních desetisekundových vzorků v desetiminutovém intervalu.

Export z 30. 12. končí v 03:05:50 SEČ. Pro trénink se použilo 161 100 vzorků od 22. 12. 00:00 do 28. 12. 05:10 SEČ. Z nich vzniklo 2 685 původních intervalů a ve 40 kopiích řad 240 simulací (40 od každého typu). Původní intervaly jsou srovnávací pozadí, jejich bezchybnost není zaručena. Jejich celková váha při učení je 12, váha každého typu poruchy 1. Uvnitř typu má každá simulace stejnou váhu. Návrh se vydává při nejméně 80% váženém podílu jedné třídy poruchy v listu. Podíl není pravděpodobnost potvrzené poruchy.

Po odstupu 3 h 30 min zahrnujícím výměnu SPS30 následovalo 45 720 vzorků od 28. 12. 08:40 do 30. 12. 03:00 SEČ. Hranice období jsou zprava otevřené. V každé ze 120 kopií byla vložena jediná změna. Stejná řada se používá opakovaně, proto nejde o 120 nezávislých skutečných poruch. Výpočet příznaků proběhl pro období odděleně bez přesahu přes servis. Při výběru dat v aplikaci se standardně načítá i okolí ±3 h, takže skóre poblíž hranic se může lišit.

## Výsledky

| Varianta | Záchyt z 120 | Záchyt alespoň 10 % oken | Medián pokrytí zachycených | Úseky na původní řadě |
|---|---:|---:|---:|---:|
| Isolation Forest, provozní práh | 14 | 13 | 100 % | 0 |
| Isolation Forest, dodatečné srovnání | 71 | 60 | 77,78 % | 6 |
| Rozhodovací strom | 94 | 84 | 92,58 % | 6 |
| Kombinace s původním prahem IF | 94 | 84 | 92,58 % | 6 |

Záchyt vyžaduje alespoň jeden nově označený interval dané stanice oproti původní řadě. Pokrytí je podíl nově označených desetiminutových oken z oken, ve kterých se změnil alespoň jeden platný vzorek PM2,5. Nejde o podíl sekund. Souvislé označené intervaly jedné stanice tvoří jeden alarmový úsek. Šest úseků během 3 × 42 h 20 min odpovídá 1,13 úseku na stanici a den. Bez nezávislého prověření nelze všechny označit za falešné alarmy.

Srovnávací práh IF 0,5641899265 byl dopočten podle šesti úseků na téže původní testovací řadě. Je to dodatečná analýza citlivosti, nikoli nezávislé ověření nového prahu. V aplikaci se tento práh nepoužívá. Strom má navíc tři vstupní veličiny a učí se přímo na simulacích ze stejného generátoru. Z rozdílu nelze odvodit obecnou převahu učení s učitelem.

| Vložená změna | Záchyt stromem z 20 | Správný první návrh z 20 | Alespoň 10 % oken z 20 |
|---|---:|---:|---:|
| Mimo rozsah | 20 | 20 | 20 |
| Zamrznutí | 20 | 20 | 20 |
| Šum | 14 | 13 | 12 |
| Posun | 18 | 10 | 18 |
| Špička | 13 | 1 | 13 |
| Drift | 9 | 6 | 1 |

V prvním nově označeném okně se typ shodoval se simulací v 70 případech. Ve 24 se lišil a ve 26 nenastal záchyt. U driftu byl medián pokrytí zachycených případů jen 4,69 %. Kombinace nepřidala žádný další zachycený případ proti stromu. Nad stejnými 3 033 vektory vstupů byly všechny třídy a podíly v listech ze scikit-learn a z C# shodné s tolerancí 10⁻¹⁰ pro podíly.

Předvolba stromu slouží k experimentům. Pro hodnocení provozní přesnosti je třeba použít další nezávislé období a doložené typy skutečných poruch. Zvlášť bych ověřil špičky vůči šumu, pomalé změny a situace, kdy se koncentrace změní na všech stanicích současně. Kontrola příznaků v provozním deníku zůstává nutná.

## Opakování výpočtu z kořene repozitáře

```powershell
python analysis/train_pm_tree.py CESTA_K_EXPORTUM VYSLEDKY
dotnet run --project analysis/ModelComparison -- VYSLEDKY
python analysis/compare_pm_models.py VYSLEDKY
```

Skript potřebuje Stations_20.12.2026.csv a SensorsSample_30.12.2026.csv. Verze použité při výpočtu byly pandas 3.1.2, NumPy 2.5.5, scikit-learn 1.10.0 a .NET 10. Učení zapíše tree.json do pracovní složky. Porovnání kontroluje třídy a podíly proti verzi vložené v projektu. Při změně tréninku je proto třeba vědomě vybrat a ověřit novou verzi. V přiložených výsledcích jsou pouze odvozené veličiny a souhrny, nikoli surové exporty.


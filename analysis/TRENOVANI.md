# Trénink a vyhodnocení modelů PM2,5

Každý úspěšný běh uloží samostatnou složku s časem UTC a názvem volby. Stávající výsledky a modely aplikace zůstanou beze změny. Oba modely potřebují souběžná data tří stanic umístěných vedle sebe. Trénink pracuje pouze s CSV. Nezapisuje do databáze.

## Současný export z 30. 12. 2026

Spusťte PowerShell v kořeni repozitáře MeteoStanice nebo rozbaleného balíčku. Do proměnné `$data` nastavte složku s exportem. Z následujících tří příkazů pro trénink stačí zvolit jeden.

```powershell
$data = 'C:\cesta\Databaze_csv\data_20.12.2026'
.\analysis\Train-Models.ps1 tree $data
.\analysis\Train-Models.ps1 iforest $data
.\analysis\Train-Models.ps1 both $data
```

| Volba | Výsledek |
|---|---|
| tree | Rozhodovací strom s učitelem, odhad typu změny |
| iforest | Isolation Forest bez učitele, skóre a příznak anomálie |
| both | Oba nově trénované modely a vyhodnocení sjednocení jejich hlášení |

Kombinace používá oba uložené modely. Třetí model se neučí. Výstupní složku lze zvolit přepínačem `-OutDir 'D:\Meteo\modely'`. Pro rychlou technickou zkoušku stromu lze použít `-TrainCopies 2 -TestCopies 1`. Zmenšená sada slouží pouze ke kontrole běhu.

Spouštěč pro tento experiment očekává SensorsSample_30.12.2026.csv a Stations_20.12.2026.csv. Pokud je přítomen jeden soubor StationAnnotations*.csv, použije se jako deník. Není-li k dispozici, skript upozorní a využije jen podpětí. Starší deník nemusí pokrývat nové období. Záznamy v deníku a podpětí slouží k vynechání referenčních událostí s odstupem 6 hodin. Trénovací třídy stromu vznikají simulací změn.

## Instalace na jiném počítači

Testováno s Pythonem 3.14 x64. V místním projektu lze využít knihovny ve složkách analysis/.venv/deps a analysis/.venv/onnx. Pro čistou instalaci použijte vlastní prostředí.

```powershell
python -m venv .venv-trenink
$py = '.\.venv-trenink\Scripts\python.exe'
& $py -m pip install -r .\analysis\requirements-training.txt
.\analysis\Train-Models.ps1 both $data -Python $py
```

## Nové exporty a jiné časové období

Obecný Python skript dovoluje zvolit názvy souborů i termíny. Následující příklad přesně odpovídá rozdělení současného experimentu. Při spuštění mimo virtuální prostředí na původním počítači lze přidat obě lokální složky knihoven do PYTHONPATH stejně jako ve spouštěči PowerShell.

```powershell
& $py .\analysis\train_models.py both `
  --samples "$data\SensorsSample_30.12.2026.csv" `
  --stations "$data\Stations_20.12.2026.csv" `
  --annotations "$data\StationAnnotations_20.12.2026.csv" `
  --from 2026-12-21T23:00Z --train-to 2026-12-28T04:10Z `
  --test-from 2026-12-28T07:40Z --to 2026-12-30T02:00Z `
  --out .\analysis\vysledky_modely
```

Časy jsou v UTC. Konce intervalů nejsou zahrnuty. Lze vynechat `--from` a `--to`, potom se použijí hranice celých desetiminutových intervalů dostupných v exportu. Hranice mezi tréninkem a testem zadejte vždy. Mezera musí být alespoň 3 hodiny kvůli centrovanému oknu D3. Příznaky se počítají pro každou část zvlášť. Generátor potřebuje pro test alespoň 34 hodin, pro trénink stromu se doporučuje týden. Při mezerách v řadách a dlouhých zásazích může být nutné vybrat delší úsek.

Výchozí trénink stromu obsahuje 40 kopií po šesti poruchách. Ve výchozím testu je 20 případů od každého typu, vždy jediná porucha v kopii. Volby `--train-copies` a `--test-copies` určují počet simulací na typ. Strom používá 9 vstupů a vážený podíl třídy nejméně 80 %. Tento podíl není kalibrovaná pravděpodobnost. Isolation Forest se učí na šesti příznacích původních řad bez vkládání poruch. Převod 300 stromů do ONNX může trvat několik minut.

## Výstupy

| Soubor nebo složka | Obsah |
|---|---|
| Vysledky.md | Přehled v češtině s výsledky a omezeními |
| metrics.csv, metrics.json | Záchyt, pokrytí, alarmové úseky, precision, recall, F1, accuracy a počty TP, FP, TN, FN |
| cases.csv, by_type.csv | Jednotlivé případy a souhrn podle typů |
| classification_*.csv, confusion_*.csv | Metriky podle tříd a matice záměn pro strom a kombinaci. Řádky jsou vložené typy, sloupce odhady. miss znamená bez záchytu, unknown označuje nález bez určení typu. |
| run.json | Vstupní soubory, období, počty kopií a verze knihoven |
| scored.csv | Vstupní vektory, identifikátory simulací a výstupy modelů. seed 0 označuje původní řadu. |
| iforest_v1 | model.onnx a model_meta.json pro C#, model.joblib pro Python a parity.json s ověřením převodu |
| pm25_tree_v1 | tree.json pro C# a tree.joblib pro Python |

K nasazení se vybírají pouze odpovídající soubory pro C# ze stejného běhu. Název formátu iforest_v1 nebo pm25_tree_v1 může mít více různě natrénovaných verzí. Rozlišuje je složka běhu a časové údaje v metadatech. Výsledky leží ve výchozím nastavení pod analysis/vysledky_modely mimo verzování.

## Kontrola v C#

V úplném repozitáři s .NET 10 lze po běhu both porovnat výstupy na stejných vektorech, aniž by se musely vyměnit modely aplikace.

```powershell
$run = (Get-ChildItem .\analysis\vysledky_modely -Directory -Filter '*_both' | Sort-Object Name -Descending | Select-Object -First 1).FullName
dotnet run --project analysis/ModelComparison -- "$run"
```

Program kontroluje třídy a podíly stromu proti evaluation.csv. Skóre a rozhodnutí z C# uloží do scored_dotnet.csv. V souboru scored.csv zůstávají výsledky Pythonu. Samostatnou kontrolu metrik spustíte příkazem `python -m unittest discover -s analysis -p test_training.py` v prostředí s nainstalovanými knihovnami.

## Interpretace

Hlavní výsledek počítá případy s alespoň 10 % nově označených oken v porovnání s původní řadou. Vedle něj je mírnější podmínka alespoň jednoho nového okna. Krátká špička může ležet v jediném okně. U driftu může první zásah představovat zlomek celé změny. Souvislé označené intervaly jedné stanice tvoří alarmový úsek. Nedostupný interval návaznost přerušuje. Úseky z původní řady mohou obsahovat dosud neověřené události.

Binární metriky porovnávají dvojice původních a změněných oken. Dlouhé poruchy přispívají více okny a stejné podklady se mohou opakovat. Pro klasifikaci se bere typ z prvního nově označeného okna. Při výpočtu makro F1 mají jednotlivé typy stejnou váhu a chybějící zásah snižuje recall. V kombinaci může přijít nejdřív hlášení Isolation Forest bez odhadu typu. Nález se pak započte jako unknown, i kdyby strom později typ navrhl.

Při opakovaném ladění zvolte novou nezávislou testovací řadu. Výběr verze podle již prohlédnutého testu by nadhodnotil její budoucí úspěšnost. Technickou shodu Pythonu a C# je třeba odlišit od ověření skutečných incidentů.


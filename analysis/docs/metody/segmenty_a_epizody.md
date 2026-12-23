# Segmenty, klasifikace a epizody

Modul: [`detekce/segmenty.py`](../../detekce/segmenty.py) · funkce `segments`, `classify`, `episodes`, `local_times`

## Segmenty (`segments`)

Detektory D1–D4 vracejí příznak pro každý 10s vzorek. Označené vzorky jedné stanice, mezi nimiž je mezera nejvýše 60 s (`slouceni_segmentu_s`), se sloučí do segmentu. Segment nese stanici, metodu, začátek, konec, trvání (konec − začátek + 10 s) a nejvyšší hodnotu PM2,5 v segmentu. D6 a D7 vytvářejí segmenty přímo.

## Klasifikace segmentů D2 (`classify`)

Každý segment Hamplova filtru dostane jednu ze tří tříd (tolerance souběhu 1 min):

| Třída | Podmínka |
|---|---|
| lokální/technická (odchylka od ostatních) | v segmentu je zároveň příznak D3 |
| společná událost (≥ 2 stanice) | bez D3 a ve stejné době má segment D2 i jiná stanice |
| jen jedna stanice, malá odchylka | ostatní případy |

## Epizody (`episodes`)

Epizoda spojuje segmenty D1–D4 **všech** stanic, které se v čase překrývají nebo jsou od sebe nejvýše 5 min. Izolované jednovzorkové segmenty D2 (chvost šumu senzoru) do epizod nevstupují. Epizoda se klasifikuje v tomto pořadí:

1. **technická (doložená)** – překrývá se s referenční anomálií téže stanice (podpětí, ruční anotace poruchy nebo vyvolané anomálie);
2. **společná událost (≥ 2 stanice)** – příznaky má alespoň dvoje stanice; jde pravděpodobně o skutečnou změnu ovzduší, i když hodnoty přesáhnou rozsah senzoru;
3. **technická (hodnota mimo rozsah senzoru)** – jediná stanice s příznakem D1;
4. **jedna stanice (podezřelá, k ověření)** – příznaky D2 nebo D3 jen u jedné stanice; může jít o lokální zdroj i o technickou anomálii.

Klasifikace je pravidlová a vychází z předpokladu souběžně umístěných stanic. Epizoda „jedna stanice“ není automaticky chyba senzoru.

## Místní čas (`local_times`)

Výpočet probíhá v UTC; sloupce `od` a `do` se ve výstupních tabulkách převádějí na místní čas (Europe/Prague).

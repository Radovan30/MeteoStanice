"""
Detekce anomalii v surovych 10s vzorcich stanic - jednotlive metody.

  parametry.py              konstanty a PARAMS (vsechny parametry na jednom miste)
  data.py                   nacteni exportu, referencni anotace, 10s mrizka
  d1_rozsah.py              D1 hodnota mimo rozsah senzoru
  d2_hampel.py              D2 Hampeluv filtr (+ citlivost na okno a k)
  d3_mezi_stanicemi.py      D3 odchylka stanice od ostatnich
  d4_zamrzla_hodnota.py     D4 zamrzla hodnota
  d5_cusum.py               D5 CUSUM (drift, zmena urovne)
  d6_isolation_forest.py    D6 Isolation Forest (strojove uceni)
  d7_vypadky.py             D7 vypadky a zpozdeni doruceni
  segmenty.py               segmenty, klasifikace, epizody
  hodnoceni.py              vyhodnoceni proti anotacim
  grafy.py                  grafy
  samostatne.py             spusteni jedne metody: python -m detekce.<modul> ...

Cely beh vsech metod: anomaly_detection.py. Dokumentace: docs/metody/.
"""

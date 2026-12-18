# DOT-TABLE1-DATA-09 — candidate for Table 1

**STEEL / 2026-11 / Russia / 5,200 thousand tonnes**, preliminary industry estimate. Versioned review copy `table1.preview.csv`, based on working table blob `82c2148ccdb1528a6587ee73a0831d33444026b5`. The only changed row is STEEL: one formerly blank value plus its row fill counters (178→179 / 183), independently confirmed unchanged. Other rows and other STEEL values remain unchanged. Do not replace the canonical file with the preview. If accepted, apply only the cell after checking its current value and regenerate aggregate counters with the approved method.

- [Rusmet, 10 Dec 2026](https://www.rusmet.ru/press-center/vypusk-stalnykh-trub-v-rossii-vyros-na-9-v-noyabre/) reports 5.2 million tonnes of steel for November separately from 0.7 million tonnes of pipes, attributing the figure to Corporation Chermet.
- [Metalworkers’ union, 11 Dec 2026](https://www.gmpr.ru/news/novosti_otrasli/28525/) corroborates the attribution, calls the values preliminary, and separates 5.2 million tonnes of steel from 4.6 million tonnes rolled products. The articles recycle the same underlying tally, so this is **one source lineage**, not independent corroboration. The Corporation Chermet original and its primary-data methodology were not verified. No Russian state statistics or statements were used for this candidate. Do not mark it confirmed before independent review. Compare with the separate worldsteel release when available; check provenance before treating it as a second independent source.

## Historical EXPORT checked but not filled

[MDIC archive and layout](https://www.gov.br/mdic/pt-br/assuntos/comercio-exterior/estatisticas/base-de-dados-bruta) and [historical interface](https://comexstat.mdic.gov.br/en/dado-historico). POST `https://api-comexstat.mdic.gov.br/historical-data?language=en`, flow import, monthly, detail country, metric FOB. For 1991–1992 unfiltered by country: 2,232 country-month records, 24 Soviet Union records, no Russia record. A second request filtered to Russia `676`, Jan 1991–Dec 1993, returned only twelve 1993 Russia records. Official Brazilian reporting classifies the observed 1991–1992 rows as USSR, not Russian Federation; no imputation or zero. The 1993 controls reproduce all four existing EXPORT cells exactly: 6,793.653; 21,286.432; 111,755.227; 73,780.634 thousand USD FOB. This is Brazil mirror data, never total Russian exports.
```text
edd56a0d55f38db72799789add5a57260962e7687137f3bbf5dcabb58e92561d  historic.json
a67c18fd86774d802fb3fbf0bc71508745595f3a4b935c2b8679ce9966f2d1d9  all-historic.json
```

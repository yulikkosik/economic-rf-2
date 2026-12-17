Only edit gemini-pilot/. Do not read unrelated files.

## Автономний інгестер таблиці №1

`auto_ingest.py` завантажує машиночитний JSON або CSV-кандидат лише за прямим HTTPS URL,
перевіряє одиницю, частоту, формат періоду, доказ походження та цілісність клітинки
і завжди створює окрему копію таблиці. Canonical `reports/block0051/table1.csv`
програмою не змінюється.

Приклад:

```bash
python3 gemini-pilot/auto_ingest.py \
  --candidate-url https://independent.example.org/table1-candidates.json \
  --code STEEL \
  --period 2026-11 \
  --output gemini-pilot/isolated_table1.csv \
  --provenance-output gemini-pilot/isolated_table1.provenance.json
```

Підтримувані поля JSON/CSV: `code` або `indicator`, `period`, `value`
(або `value_thousand_tonnes`), `unit`, `frequency`, `source_url`, `observed_date`
(або `publication_date`) і `citation` (або `source_kind`).

Програму не слід запускати для Росстату, ЦБ РФ або російських державних доменів.
Вона відмовляється при дублюванні, невідповідності одиниці чи частоти,
наявному значенні в цільовій клітинці та помилках завантаження.\n

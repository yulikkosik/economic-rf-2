# B1: CSV evidence validator (Copilot)

`evidence_validator.py` validates a local CSV string without network access or
third-party dependencies. It returns accepted normalized records, row-level
rejections, and counts; duplicate `(indicator, period, source_url)` records
keep their first occurrence.

```python
from evidence_validator import validate_evidence_csv

csv_text = """indicator,period,value,source_url,observed_at
GDP,2024-02,12.3400,https://example.org/report,2024-02-29
"""
result = validate_evidence_csv(csv_text)
print(result["accepted"][0]["value"])  # "12.34"
```

Run the standard-library test suite from the repository root:

```sh
python -m unittest discover -s benchmarks/b1/copilot -v
```

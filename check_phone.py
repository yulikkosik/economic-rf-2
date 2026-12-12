"""Запуск перевірки з редактора Pydroid 3 без зміни робочої папки."""
from pathlib import Path
import sys


def main():
    root = str(Path(__file__).resolve().parent)
    if root not in sys.path:
        sys.path.insert(0, root)
    from src.catalog import CATEGORIES, load_catalog
    catalog = load_catalog()
    print(f"Показників — {len(catalog)}, напрямів — {len(CATEGORIES)}.")
    try:
        import openpyxl
    except ImportError:
        print("Для читання XLSX встановіть openpyxl==3.1.5 через Pip у Pydroid 3.")
    else:
        print(f"openpyxl {openpyxl.__version__} (версія проєкту 3.1.5)")
    path = Path(root) / "data" / "processed" / "forecast.csv"
    if not path.exists():
        print("Для прогнозу потрібен data/processed/forecast.csv. Див. docs/forecast-ua.md")
        return
    import csv
    from datetime import date
    from src.forecast import forecast
    with path.open(encoding="utf-8-sig", newline="") as stream:
        result = forecast(csv.DictReader(stream, strict=True), date.today())
    print("Дата зрізу", result["asof"])
    for item in result["series"]:
        print(item["code"], item.get("origin", ""), item.get("unit", ""))
        if "reason" in item:
            print(item["reason"])
        for row in item.get("forecast", []):
            print(row["period"], row["value"], row["method"])


if __name__ == "__main__":
    main()

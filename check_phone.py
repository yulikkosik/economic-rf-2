"""Офлайн-перевірка каталогу кнопкою запуску в Pydroid 3."""

import os
from pathlib import Path
import runpy
import sys


def main():
    root = Path(__file__).resolve().parent
    os.chdir(root)
    # Редактор може запускати файл без теки проєкту в шляху пошуку модулів.
    sys.path.insert(0, str(root))
    runpy.run_module("src.catalog", run_name="__main__")


if __name__ == "__main__":
    main()

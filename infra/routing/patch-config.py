"""Накладывает valhalla-overrides.json на сгенерированный valhalla.json (рекурсивно по ключам).

Образ valhalla-scripted только ДОБАВЛЯЕТ отсутствующие ключи (update_existing_config),
поэтому наши значения после этого сохраняются между перезапусками.
"""

import json
import sys
from pathlib import Path


def merge(base: dict, extra: dict) -> None:
    for key, value in extra.items():
        if key.startswith("_"):
            continue
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge(base[key], value)
        else:
            base[key] = value


config_path, overrides_path = Path(sys.argv[1]), Path(sys.argv[2])
config = json.loads(config_path.read_text())
merge(config, json.loads(overrides_path.read_text()))
config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False))
print(f"настройки применены: {config_path}")

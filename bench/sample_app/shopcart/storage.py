import json
from pathlib import Path


def load_config(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_order(path: Path, order: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(order, f)

"""Aggregate sales from a CSV file of `sku,quantity,price` rows, streaming row by row."""

from __future__ import annotations

import csv
import sys
from pathlib import Path


def revenue_by_sku(path: Path) -> dict[str, float]:
    totals: dict[str, float] = {}
    with path.open(newline="") as f:
        for sku, quantity, price in csv.reader(f):
            totals[sku] = totals.get(sku, 0.0) + int(quantity) * float(price)
    return totals


def main(argv: list[str]) -> int:
    totals = revenue_by_sku(Path(argv[0]))
    print(f"{len(totals)} skus, revenue {sum(totals.values()):.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

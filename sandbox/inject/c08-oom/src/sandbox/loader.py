"""Aggregate sales from a CSV file of `sku,quantity,price` rows."""

from __future__ import annotations

import csv
import sys
from pathlib import Path


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return [{"sku": sku, "quantity": quantity, "price": price} for sku, quantity, price in csv.reader(f)]


def revenue_by_sku(path: Path) -> dict[str, float]:
    totals: dict[str, float] = {}
    for row in read_rows(path):
        totals[row["sku"]] = totals.get(row["sku"], 0.0) + int(row["quantity"]) * float(row["price"])
    return totals


def main(argv: list[str]) -> int:
    totals = revenue_by_sku(Path(argv[0]))
    print(f"{len(totals)} skus, revenue {sum(totals.values()):.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

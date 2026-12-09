# Usage

```python
from sandbox.pricing import total

total([(19.99, 2)], percent=10)
```

Discounts are applied before tax. `percent` must be between 0 and 100.

Run the sales loader on a CSV of `sku,quantity,price` rows:

```bash
python -m sandbox.loader sales.csv
```

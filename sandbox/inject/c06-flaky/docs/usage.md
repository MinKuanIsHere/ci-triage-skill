# Usage

```python
from sandbox.pricing import total

total([(19.99, 2)], percent=10)
```

Run the sales loader on a CSV of `sku,quantity,price` rows:

```bash
python -m sandbox.loader sales.csv
```

The loader streams the file, so memory use stays flat for large exports.

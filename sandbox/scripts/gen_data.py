"""Write a synthetic sales CSV: python scripts/gen_data.py OUT ROWS"""

import random
import sys

out, rows = sys.argv[1], int(sys.argv[2])
rng = random.Random(42)
with open(out, "w") as f:
    for i in range(rows):
        f.write(f"sku-{i % 5000},{rng.randint(1, 9)},{rng.uniform(1, 99):.2f}\n")

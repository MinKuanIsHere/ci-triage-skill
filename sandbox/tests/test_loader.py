import pytest

from sandbox.loader import revenue_by_sku


@pytest.mark.parametrize("rows", [1, 10, 100])
def test_revenue_by_sku(tmp_path, rows):
    path = tmp_path / "sales.csv"
    path.write_text("".join(f"sku-{i % 3},2,1.5\n" for i in range(rows)))
    totals = revenue_by_sku(path)
    assert round(sum(totals.values()), 2) == round(rows * 3.0, 2)

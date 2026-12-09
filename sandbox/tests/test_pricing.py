import pytest

from sandbox.pricing import discount, subtotal, total


@pytest.mark.parametrize("price, qty", [(round(1.25 * i, 2), q) for i in range(1, 21) for q in (1, 3)])
def test_subtotal_single_item(price, qty):
    assert subtotal([(price, qty)]) == round(price * qty, 2)


@pytest.mark.parametrize("percent", list(range(0, 101, 5)))
def test_discount_range(percent):
    assert discount(200.0, percent) == round(200.0 * (1 - percent / 100), 2)


@pytest.mark.parametrize("percent", [-1, 101, 150])
def test_discount_rejects_out_of_range(percent):
    with pytest.raises(ValueError):
        discount(10.0, percent)


def test_total_applies_tax_after_discount():
    assert total([(100.0, 1)], percent=10) == 94.5

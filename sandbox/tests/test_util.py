import pytest

from sandbox.util import chunks, slugify


@pytest.mark.parametrize("n", range(30))
def test_slugify_numbered_titles(n):
    assert slugify(f"Product Title #{n}!") == f"product-title-{n}"


@pytest.mark.parametrize("size", range(1, 11))
def test_chunks_cover_all_items(size):
    items = list(range(25))
    assert [x for chunk in chunks(items, size) for x in chunk] == items


def test_chunks_rejects_zero():
    with pytest.raises(ValueError):
        list(chunks([1], 0))

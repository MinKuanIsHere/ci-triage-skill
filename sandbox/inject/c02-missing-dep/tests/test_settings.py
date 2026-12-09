from sandbox.settings import load


def test_load_settings(tmp_path):
    path = tmp_path / "store.yaml"
    path.write_text("currency: EUR\ntax_rate: 0.2\n")
    assert load(path) == {"currency": "EUR", "tax_rate": 0.2}

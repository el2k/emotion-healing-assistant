from app import config


def test_first_start_persists_generated_secret(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.delenv("JWT_SECRET", raising=False)
    first = config._jwt_secret(False)
    assert (tmp_path / "data" / ".jwt_secret").read_text() == first
    assert first and config._jwt_secret(False) == first
    monkeypatch.setenv("JWT_SECRET", "explicit-test")
    assert config._jwt_secret(False) == "explicit-test"
    assert (tmp_path / "data" / ".jwt_secret").read_text() == first

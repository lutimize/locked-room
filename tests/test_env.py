import os

from run import load_env


def test_env_file_fills_gaps_but_never_overrides(tmp_path, monkeypatch):
    monkeypatch.setenv("LR_SET", "from shell")
    monkeypatch.delenv("LR_NEW", raising=False)
    f = tmp_path / ".env"
    f.write_text("# LR_COMMENT=1\nLR_SET=file\nLR_NEW='http://public@127.0.0.1/1'\n", encoding="utf-8")
    load_env(f)
    assert os.environ["LR_SET"] == "from shell"
    assert os.environ["LR_NEW"] == "http://public@127.0.0.1/1"
    assert "# LR_COMMENT" not in os.environ and "LR_COMMENT" not in os.environ
    monkeypatch.delenv("LR_NEW")
    load_env(tmp_path / "missing")

from bot.main import split_text

def test_split_text_limit():
    s = "hello " * 1000
    parts = split_text(s, 100)
    assert all(len(p) <= 100 for p in parts)
    assert "".join(parts).replace(" ", "") == s.strip().replace(" ", "")

def test_empty():
    assert split_text("") == ["(pusta odpowiedź)"]

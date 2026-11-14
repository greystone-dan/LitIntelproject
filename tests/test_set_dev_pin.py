import getpass

import pytest

from scripts import set_dev_pin


def _run(monkeypatch, capsys, answers):
    values = iter(answers)
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": next(values))
    code = set_dev_pin.main()
    return code, capsys.readouterr().out


@pytest.mark.parametrize("pin", ["1234", "1234567", "abc", "ünïcode123", "tab\tchar12"])
def test_short_or_odd_pins_are_refused(monkeypatch, capsys, pin):
    code, out = _run(monkeypatch, capsys, [pin])
    assert code == 1 and "at least 8 characters" in out and "ILIT_DEV_PIN_HASH" not in out


def test_eight_characters_with_letters_is_accepted(monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, ["blue-door-42", "blue-door-42"])
    assert code == 0 and out.startswith("ILIT_DEV_PIN_HASH=scrypt$")


def test_mismatch_is_refused(monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, ["blue-door-42", "blue-door-43"])
    assert code == 1 and "did not match" in out

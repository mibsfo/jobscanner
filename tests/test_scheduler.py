from datetime import datetime

from jobscanner import scheduler


def test_due_logic():
    s = {"time": "07:47"}
    assert scheduler._due(s, None, datetime(2026, 12, 7, 9, 0))
    assert not scheduler._due(s, datetime(2026, 12, 7, 7, 50), datetime(2026, 12, 7, 9, 0))
    assert scheduler._due(s, datetime(2026, 12, 6, 7, 50), datetime(2026, 12, 7, 9, 0))       # missed today
    assert not scheduler._due(s, datetime(2026, 12, 6, 7, 50), datetime(2026, 12, 7, 6, 0))   # not time yet


def test_command_and_plist(monkeypatch):
    monkeypatch.setenv("JOBSCANNER_CMD", "/opt/js/jobscanner")
    assert scheduler.command() == ["/opt/js/jobscanner", "scan", "--scheduled"]
    plist = scheduler._plist(7, 47)
    assert "<integer>7</integer>" in plist and "<integer>47</integer>" in plist and "/opt/js/jobscanner" in plist

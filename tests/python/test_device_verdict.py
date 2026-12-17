import pytest

from tools.device_report import overall_verdict


@pytest.mark.parametrize("soc, magicos, token, start", [
    ("SM8635", "MagicOS_10.0.0", "OK", "Very likely:"),      # MagicPad 2, the tested device
    ("SM8635", "MagicOS_9.0.0", "OK", "Likely:"),            # e.g. HONOR 200 Pro before the update
    ("SM7550", "MagicOS_10.0.0", "OK", "Uncertain"),        # e.g. HONOR 200 (Snapdragon 7 Gen 3)
    ("", "", "OK", "Uncertain"),
    ("SM8635", "MagicOS_10.0.0", "MISSING", "Not supported"),
    ("SM8635", "MagicOS_10.0.0", "UNKNOWN", "Unknown"),
])
def test_overall_verdict(soc, magicos, token, start):
    assert overall_verdict(soc, magicos, token).startswith(start)

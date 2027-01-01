"""Tests for the order of select options taken from the device enum."""

from __future__ import annotations

from custom_components.homeconnect_ws.select import _option_order


def test_spin_speed_options_are_ordered() -> None:
    """Test the WG66B2AK1 spin speeds, stored as text keys, come out in a readable order."""
    stored = {
        "0": "Off",
        "1": "UlOff",
        "100": "RPM1000",
        "119": "UlHigh",
        "120": "RPM1200",
        "140": "RPM1400",
        "150": "RPM1500",
        "160": "RPM1600",
        "253": "RinseHold",
        "254": "Auto",
        "255": "Max",
        "39": "UlLow",
        "40": "RPM400",
        "60": "RPM600",
        "70": "RPM700",
        "79": "UlMedium",
        "80": "RPM800",
        "90": "RPM900",
    }
    items = [(int(key), value) for key, value in stored.items()]

    assert [value for _, value in sorted(items, key=_option_order)] == [
        "Off",
        "RPM400",
        "RPM600",
        "RPM700",
        "RPM800",
        "RPM900",
        "RPM1000",
        "RPM1200",
        "RPM1400",
        "RPM1500",
        "RPM1600",
        "UlOff",
        "UlLow",
        "UlMedium",
        "UlHigh",
        "RinseHold",
        "Auto",
        "Max",
    ]

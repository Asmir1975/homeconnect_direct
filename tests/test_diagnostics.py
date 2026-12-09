"""Diagnostics hide addresses, identifiers and user text, and keep what analysis needs."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from custom_components.homeconnect_ws.diagnostics import (
    USER_TEXT,
    async_get_config_entry_diagnostics,
    host_kind,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeconnect_websocket.testutils import MockApplianceType

FIXTURES = Path(__file__).parent / "fixtures"
# Made-up identifiers in the shape the appliances report them.
SECRETS = {
    "deviceID": "012345678901234567",
    "serialNumber": "012345678901234567",
    "mac": "02-00-00-AA-BB-CC",
    "shipSki": "0123456789ABCDEF0123456789ABCDEF01234567",
}


@pytest.mark.parametrize(
    ("name", "host", "kind"),
    [
        ("hb774g1b1_oven", "192.0.2.10", "ipv4 private"),
        ("tq703d07_coffeemaker", "SIEMENS-CoffeeMaker-012345678901234567", "hostname"),
        ("sx63hx52be_dishwasher", "2001:db8::10", "ipv6 private"),
        ("wnc244070_washerdryer", "192.0.2.11", "ipv4 private"),
    ],
)
async def test_diagnostics_hide_private_data(
    hass: HomeAssistant,
    mock_homeconnect_appliance: MockApplianceType,
    name: str,
    host: str,
    kind: str,
) -> None:
    """No address, key, identifier or user text reaches the output, the rest stays."""
    fixture = json.loads((FIXTURES / f"{name}.json").read_text())
    description = deepcopy(fixture["entry_data"]["description"])
    description["info"].update(SECRETS)
    appliance = await mock_homeconnect_appliance(description=description)
    appliance.session.service_versions = {"ro": 1}
    for state in fixture["appliance_state"]["entities"]:
        if state["name"] in appliance.entities and state["value_raw"] is not None:
            await appliance.entities[state["name"]].update({"value": state["value_raw"]})
    raw = {state["name"]: state for state in appliance.dump()["entities"]}
    user_text = [s["value"] for key, s in raw.items() if USER_TEXT.search(key) and s["value"]]
    data = {
        "host": host,
        "psk": "c2VjcmV0LXBzay12YWx1ZQ",
        "aes_iv": "c2VjcmV0LWl2",
        "device_id": SECRETS["deviceID"],
        "mode": "TLS",
        "name": "SIEMENS Oven",
        "description": description,
    }
    entry = SimpleNamespace(data=data, runtime_data=SimpleNamespace(appliance=appliance))

    result = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(result, ensure_ascii=False)

    for secret in [host, data["psk"], data["aes_iv"], *SECRETS.values(), *user_text]:
        assert secret not in text
    assert result["entry_data"]["host"] == kind
    assert result["entry_data"]["mode"] == "TLS"
    info = result["entry_data"]["description"]["info"]
    assert info["vib"] == description["info"]["vib"]
    assert info["brand"] == description["info"]["brand"]
    assert info["eNumber"] == description["info"]["eNumber"]
    states = {state["name"]: state for state in result["appliance_state"]["entities"]}
    assert states.keys() == raw.keys()
    for key, state in states.items():
        if not USER_TEXT.search(key) or not raw[key]["value"]:
            assert state == raw[key]
    assert result["appliance_state"]["service_versions"] == {"ro": 1}


def test_user_text_names() -> None:
    """Names from the stored profiles that carry user text."""
    for key in (
        "BSH.Common.Setting.Favorite.001.Name",
        "BSH.Common.Option.ProgramName",
        "ConsumerProducts.CoffeeMaker.Option.DisplayName",
        "LaundryCare.Washer.Setting.IDos1.ContentName",
        "LaundryCare.Dryer.Setting.ConnectedDry.UserHint",
    ):
        assert USER_TEXT.search(key)
    for key in (
        "LaundryCare.Common.Status.Version.Smm.HcFw",
        "BSH.Common.Setting.ApplianceDateTime",
        "BSH.Common.Status.OperationState",
    ):
        assert not USER_TEXT.search(key)


@pytest.mark.parametrize(
    ("host", "kind"),
    [
        ("192.168.1.20", "ipv4 private"),
        ("169.254.10.20", "ipv4 link-local"),
        ("[fe80::1%eth0]", "ipv6 link-local"),
        ("fd00::20", "ipv6 ula"),
        ("2a00::20", "ipv6 global"),
        ("BOSCH-HCS01OVN1-0123456789AB", "hostname"),
    ],
)
def test_host_kind(host: str, kind: str) -> None:
    """Family and scope stay visible, IPv6 setups differ there."""
    assert host_kind(host) == kind

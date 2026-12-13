![Home Connect Direct: local control for Bosch, Siemens and Neff appliances](https://raw.githubusercontent.com/Asmir1975/homeconnect_direct/main/assets/banner.png)

[![Version](https://img.shields.io/github/v/release/Asmir1975/homeconnect_direct?style=flat-square&logo=github&color=007ec6&logoColor=white)](https://github.com/Asmir1975/homeconnect_direct/releases)
[![GitHub stars](https://img.shields.io/github/stars/Asmir1975/homeconnect_direct?style=flat-square&color=007ec6)](https://github.com/Asmir1975/homeconnect_direct/stargazers)
[![GitHub downloads](https://img.shields.io/github/downloads/Asmir1975/homeconnect_direct/total?style=flat-square&color=007ec6)](https://github.com/Asmir1975/homeconnect_direct/releases)

<div align="center">

Control Bosch, Siemens and Neff appliances from Home Assistant over your local network.

⭐ If this helps you, a star makes it easier for others to find.

</div>

## Why Home Connect Direct

- Sign in to Home Connect during setup. You don't need the desktop tool, and it works on any device.
- Local after setup: your appliances talk to Home Assistant directly.
- Actively maintained, with regular bug fixes and new features.

## Supported devices

| Device | Status | Device | Status |
|---|---|---|---|
| 🍽️ Dishwasher | ✅ Supported | 🧺 Washing machine | ✅ Supported |
| 🔥 Hob | ✅ Supported | 🧊 Fridge / Freezer | ✅ Supported |
| ♨️ Oven | ✅ Supported | ☕ Coffee machine | ✅ Supported |
| 💨 Hood | ✅ Supported | 👕 Dryer | ✅ Supported |

> [!NOTE]
> Two washing machines, hoods or ovens can behave quite differently.<br>
> If yours doesn't work as expected, open an issue with a debug log and the diagnostics.<br>
> That's the only way we can track it down.

## Get started

> [!NOTE]
> Only relevant if you come from another Home Connect Local integration.<br>
> Both use the `homeconnect_ws` folder, so only one can be installed and the Marketplace refuses this one.<br>
> If you want to switch, see [this discussion](https://github.com/Asmir1975/homeconnect_direct/discussions/261).

1. Add the repository and install it.

   [![Open your Home Assistant instance and open this repository.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Asmir1975&repository=homeconnect_direct&category=integration)

   Or add it by hand:

   - **Home Assistant 2026.11 or newer:** Settings → Marketplace → **Add from link**<br>
     Enter `https://github.com/Asmir1975/homeconnect_direct`, then **Install**.<br>
     The first time, Home Assistant asks you to connect GitHub.
   - **Older versions:** HACS → Custom repositories → the same URL, type Integration.<br>
     Download it and restart Home Assistant.

2. Add the integration and choose **Sign in with Home Connect**.

   [![Open your Home Assistant instance and start setting up Home Connect Direct.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=homeconnect_ws)

   <sub>Or upload a profile ZIP from the [profile downloader](https://github.com/bruestel/homeconnect-profile-downloader).</sub>

   <sub>If Home Assistant already found your appliance, click **Add** on it under Settings → Devices & Services instead.</sub>

3. Approve access, copy the full URL from your browser's address bar into the form, then pick your appliance.<br>
   The page after approval won't load. That's normal. [Guide with screenshots](https://github.com/Asmir1975/homeconnect_direct/discussions/102)

   <sub>You log in on the Home Connect page. Home Assistant only keeps the appliance profile.</sub>

4. If your appliance isn't found, enter its IP address. Your router lists it.

   Appliance in another VLAN or subnet? It may only answer devices in its own. Source NAT on your router can help, see this [MikroTik example](https://github.com/Asmir1975/homeconnect_direct/discussions/216).

## Issues & feature requests

[Open an issue](https://github.com/Asmir1975/homeconnect_direct/issues) and attach:

- a **debug log** (see below)
- the **diagnostics** of the appliance:<br>
  Settings → Devices & Services → Home Connect Direct → your appliance → **Download diagnostics**.<br>
  The file contains the appliance profile and current values.<br>
  Keys, serial number, device IDs, MAC address and favorite and program names you entered are removed. The IP address is replaced by its type, for example `ipv4 private`.

  <img src="https://raw.githubusercontent.com/Asmir1975/homeconnect_direct/main/assets/diagnostics_button.png" alt="Download diagnostics" width="300">

## Debug logging

**In the UI (recommended)**: Settings → Devices & Services → Home Connect Direct → ⋮ → **Enable debug logging**. Reproduce the problem and disable it again. For problems during startup, restart Home Assistant once in between.

<img src="https://raw.githubusercontent.com/Asmir1975/homeconnect_direct/main/assets/debug_menu.png" alt="Enable debug logging" width="220">

The integration writes its own cleaned log to `config/homeconnect_direct_export/`. Attach that file to your issue.<br>
You can get it with the File editor or Samba, for example. You don't need the log Home Assistant offers for download.

- Replaced or removed: IP and MAC addresses, serial numbers and device IDs, keys, Wi-Fi names, your device names, names of paired phones and entity IDs, favorite and program names you entered.
- Kept: model, firmware, setting and status values, error codes and timestamps. Addresses keep their type (IPv4 or IPv6, local or public), so network problems stay visible.
- Messages of other integrations are left out unless they concern this integration.
- Each time you enable debug logging a new file is created. Delete old ones when you no longer need them.

**Optional, `configuration.yaml`**: add this and restart Home Assistant to get the full log from the start. No cleaned file is written, so check the log before you post it.

```yaml
logger:
  logs:
    custom_components.homeconnect_ws: debug
    homeconnect_websocket: debug
```

[![Open your Home Assistant instance and show your logs.](https://my.home-assistant.io/badges/logs.svg)](https://my.home-assistant.io/redirect/logs/)

<sub>Credits: [bruestel](https://github.com/bruestel) for the [profile downloader](https://github.com/bruestel/homeconnect-profile-downloader), our sign-in uses the same flow.</sub>

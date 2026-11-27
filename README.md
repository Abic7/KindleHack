# KindleHack: Kindle 4 e-ink dashboard

Turn an old **Kindle 4 (non-touch, 2011)** into an always-on e-ink home dashboard: two cities' time and weather, today's calendar split into two columns, and a quote of the day.

<p align="center">
  <img src="docs/preview.png" width="300" alt="Dashboard preview (sample data)">
  &nbsp;&nbsp;
  <img src="docs/kindle-photo.jpg" width="300" alt="Dashboard running on a Kindle 4">
</p>

The Kindle doesn't do any real work. A small Python program on an always-on machine (an old Android tablet works well) builds a 600×800 greyscale PNG, and the Kindle connects to your home Wi-Fi only every few hours (6 by default), downloads one ready-made frame per minute, then switches Wi-Fi off and suspends between minutes. It wakes once a minute to draw the right frame, so the clock stays correct while the battery lasts for weeks.

## How it works

```mermaid
flowchart TB
  subgraph Internet
    GC["Google Calendar<br/>secret iCal feed"]
    OM["Open-Meteo<br/>weather API"]
  end
  subgraph Server["Always-on machine (Android/Termux, Windows, Linux, macOS)"]
    F["Fetch + cache<br/>calendar every 2 h, weather every 3 h"] --> R["Render 600×800 PNG<br/>every 60 s"] --> S["HTTP server<br/>serves only the PNG"]
  end
  subgraph Kindle["Kindle 4 (jailbroken)"]
    L["loop.sh<br/>sync every 6 h, then suspend"] --> E["eips<br/>draw full screen"]
  end
  GC --> F
  OM --> F
  S -- "home Wi-Fi, plain HTTP" --> L
```

- **Pull, not push:** the Kindle asks for the latest image, so either side can restart without breaking the other.
- **The Kindle stays simple:** its 2011 software only downloads and displays one picture.
- **Secrets stay on the server:** the calendar URL lives only in `renderer/config.json` (git-ignored) and is never sent to the Kindle. See [SECURITY.md](SECURITY.md).

## What you need

- A **Kindle 4 non-touch**. This was tested on firmware **4.1.4**. Other models need different jailbreaks and are untested.
- An **always-on machine** on the same network, running **Python 3.11+** (required by the pinned Pillow 13): an Android tablet with Termux, or a Windows, Linux or macOS machine.
- **2.4 GHz Wi-Fi.** The Kindle 4 can't join 5 GHz networks.
- A Google Calendar, or any calendar that publishes an iCal (`.ics`) URL. This is optional; the dashboard runs without one.

## Repository layout

```
renderer/                 Python renderer + HTTP server (runs on the always-on machine)
  dashboard.py
  config.example.json     copy to config.json and edit (config.json is git-ignored)
  requirements.txt        pinned dependencies
  quotes.txt              one "text | author" per line
  run-dashboard.bat       Windows launcher
  fonts/                  DejaVu fonts (used where system fonts are missing, e.g. Android)
android/                  setup.sh, start.sh, stop.sh, boot-dashboard.sh (Termux)
kindle-extension/
  dashboard/              copied to the Kindle's extensions/ folder
    config.xml, menu.json KUAL menu definition
    server.example.txt    copy to server.txt with your renderer's URL (git-ignored)
    hidebar.txt           1 = hide the Kindle UI while running, 0 = keep it
    bin/                  start.sh, loop.sh, lib.sh, once.sh, stop.sh
docs/                     README images
LICENSE, SECURITY.md
```

## Part 1: Prepare the Kindle (jailbreak + KUAL)

This repository doesn't redistribute any jailbreak or Kindle tools. Get them from the original sources below and follow their instructions; the community guides are kept up to date. In outline:

1. **Back up** the Kindle's `documents` folder over USB.
2. **Jailbreak:** follow the Kindle 4 guide at [kindlemodding.org](https://kindlemodding.org/jailbreaking/Legacy/K4-Jailbreak/). You copy the jailbreak files to the Kindle, restart into diagnostics mode, then choose *D → R → Q*. A "You are Jailbroken" item appears when it worked. The release zip also contains an uninstall `.bin`; keep it.
3. **MobileRead Kindlet Kit (MKK):** MobileRead users report that KUAL on the Kindle 4 shows "Mobileread Kindlet Kit is not installed" without it. From `kindle-mkk-20141129-r18833` (the [MobileRead thread](https://www.mobileread.com/forums/showthread.php?t=225030), which needs a free account), copy `Update_mkk-20141129-k4-ALL_install.bin` to the Kindle's root folder, then run *Menu → Settings → Menu → Update Your Kindle*.
4. **KUAL:** put the legacy `KUAL-KDK-1.0.azw2` from [kindlemodding.org](https://kindlemodding.org/jailbreaking/Legacy/post-jailbreak/installing-kual-mrpi/) into the Kindle's `documents` folder. It appears in the library as "KUAL".
5. *Optional:* create an empty folder named `update.bin.tmp.partial` in the Kindle's root. It is documented as an update blocker for newer (5.x) firmware. It is untested on the Kindle 4 but harmless, and Amazon is no longer releasing Kindle 4 updates.

## Part 2: Run the renderer

### Android tablet (Termux)

1. Install **Termux** and **Termux:Boot** from [F-Droid](https://f-droid.org/). The Play Store build is unofficial and lags behind. Open Termux:Boot once.
2. Get this repository onto the tablet, for example with `pkg install git` then `git clone https://github.com/Abic7/KindleHack`, or by downloading the zip and unzipping it.
3. In Termux:
   ```sh
   cd KindleHack                   # the folder you cloned or unzipped
   bash android/setup.sh
   nano ~/kindle-dashboard/config.json      # set ics_url, cities, etc.
   ~/kindle-dashboard/start.sh              # prints the URL the Kindle needs
   ```
4. In Android settings, set Termux's battery usage to **Unrestricted**, so the dashboard isn't killed in the background.
5. Give the tablet a fixed address (a DHCP reservation in your router), so the Kindle's URL keeps working.

`~/kindle-dashboard/stop.sh` stops it. Logs go to `~/kindle-dashboard/dash.log`. The script in `~/.termux/boot/` starts it after a reboot.

### Windows

1. Install Python 3.11+ from python.org, and tick **Add Python to PATH** in the installer.
2. Copy `renderer/config.example.json` to `renderer/config.json` and edit it.
3. Double-click `renderer/run-dashboard.bat`. It installs the pinned dependencies and prints the URL. If Windows Firewall asks, allow access on **private networks** only.

### Linux / macOS

Needs Python 3.11+. On Debian or Ubuntu, also `sudo apt install python3-venv`.

```sh
cd renderer
cp config.example.json config.json   # then edit it
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python dashboard.py
```

On every platform, open the printed URL (`http://<machine-ip>:8765/dash.png`) in a browser to preview the dashboard.

## Part 3: Install the Kindle extension

1. Plug the Kindle into a computer.
2. Copy `kindle-extension/dashboard` into the Kindle's `extensions` folder, giving `extensions/dashboard/...`.
3. In that folder, copy `server.example.txt` to `server.txt` and replace the address with the URL the renderer printed.
   If the renderer's address later changes (a new DHCP lease), the Kindle looks for it on its own network and updates `server.txt` itself. Reserving a fixed address for the renderer in your router is still the more reliable fix.
4. Eject and unplug. Turn Wi-Fi on and join your 2.4 GHz network.
5. Open **KUAL → Dashboard → Start dashboard**.

**KUAL menu:**

| Item | What it does |
|---|---|
| Start dashboard | Starts the loop: syncs frames, draws one per minute, suspends in between |
| Stop dashboard | Stops the loop and restores the normal Kindle screen |
| Sync now | Fetches fresh frames immediately (if the dashboard is running, at its next wake-up) |

**Full screen and exiting:** by default (`hidebar.txt` = `1`) the dashboard pauses the Kindle's own interface so the status bar doesn't draw over it. While it runs, KUAL isn't on screen. To exit:
- Press **Home**. This uses the Kindle's `waitforkey` utility when present. It isn't verified on every device, so test it once.
- Or **hold the power button for about 20 seconds** to restart the Kindle. The dashboard doesn't start again by itself.

Set `hidebar.txt` to `0` to keep the Kindle UI running. The status bar then stays visible, and KUAL should remain reachable. This mode is untested.

The extension writes a log to `extensions/dashboard/dashboard.log`, which you can read over USB.

## Configuration (`renderer/config.json`)

| Key | Default | Meaning |
|---|---|---|
| `timezone` | `Australia/Melbourne` | Time zone for "today" and the *Updated* footer. Daylight saving follows the IANA database automatically |
| `clock_format` | `12h` | `12h` shows 1:19 PM; set `24h` for 13:19 |
| `cities` | Melbourne, Delhi | Exactly two `{name, lat, lon, tz}` entries; shown left and right |
| `show_clock` | `true` | Big clock for each city. Set `false` if you already have a clock; the Kindle then wakes every `frame_step_min` instead of every minute, which saves a lot of battery |
| `show_date` | `false` | Big date in place of the clock (only used when `show_clock` is `false`) |
| `weather_style` | `strip` | With the clock and date off: `strip` shows current conditions plus a 3-day chart (icons, highs and lows, rain chance inside the cloud). `text` keeps the older text-only look |
| `forecast_days` | `3` | Days of forecast in the text layouts (the clock layout has room for 2) |
| `frame_step_min` | `1` with clock, `30` without | Minutes between frames. Must divide 60 |
| `crisp_text` | `true` | Draw small text without anti-aliasing so it stays sharp on e-ink |
| `aqi_city` | second city | City that gets an air-quality line (US AQI, from Open-Meteo, no key). `""` turns it off |
| `pollen_source` | `""` | `google` (Google Pollen API, needs `pollen_api_key`), `melbournepollen` (reads today's grass level from the Melbourne Pollen website, see the note below), or `""` for off (or Google if a key is set) |
| `pollen_api_key` | `""` | Google Maps Pollen API key. Needs a billing-enabled Google Cloud project; set a quota cap |
| `pollen_city` | first city | Which city the pollen line is shown under |
| `pollen_refresh_min` | same as `weather_refresh_min` | Pollen and air quality are refreshed whenever that city's weather is |
| `ics_url` | `""` | Secret iCal URL. Empty = calendar section shows a setup hint |
| `split_prefix` | `T:` | Events whose title starts with this (case-insensitive) go in the second column, prefix removed |
| `split_label` | `TO DO` | Heading of the second column |
| `calendar_refresh_min` | `120` | How often the calendar is re-downloaded |
| `weather_refresh_min` | `180` | How often the weather is re-downloaded |
| `render_every_sec` | `60` | How often the preview PNG (`/dash.png`) is redrawn |
| `sync_every_hours` | `6` | How often the Kindle connects to Wi-Fi and downloads frames (1 to 24) |
| `clock_margin_min` | `120` | Spare minutes of frames beyond the next sync, in case a sync fails |
| `full_refresh_every_min` | `60` | Flashing full refresh interval, to clear ghosting (0 = only after syncs) |
| `kindle_retry_min` | `15` | Retry delay after a failed sync |
| `sync_after_wifi_on_min` | `30` | Minutes to wait after your router's Wi-Fi comes back before syncing |
| `wifi_off` | see example | Periods your home Wi-Fi is switched off (`start_days`, `from`, `to`); the Kindle won't try to sync then |
| `retry_after_failure_min` | `10` | After a failed download, wait this long before trying again |
| `bind` | `0.0.0.0` | Address the server listens on. `0.0.0.0` = all interfaces (the Kindle needs LAN access) |
| `port` | `8765` | HTTP port |

If a download fails, the last good data stays on screen, the footer adds "offline: showing saved data", and the renderer waits `retry_after_failure_min` before trying again. Each column shows as many events as fit (5 in the clock layouts, 8 in the strip layout), plus "+N more".

**Pollen:** Google's Pollen API covers Australia (not India) and needs billing enabled. The `melbournepollen` option fetches the public Melbourne Pollen home page about every 3 hours and shows today's grass level. That site's terms restrict reproducing its information without written permission, so only turn it on if you have asked AirHealth / Melbourne Pollen and they are happy with your use. It is off by default, and it stops showing if the page layout changes.

**Kindle battery:** put a number in `extensions/dashboard/tick.txt` on the Kindle (it must divide 60, e.g. `5`) to wake less often when the clock is on. With `show_clock` off the server's `frame_step_min` is used instead.

**Google Calendar's secret iCal URL:** go to *Settings → Settings for my calendars → (your calendar) → Integrate calendar → Secret address in iCal format*. Google refreshes this feed on its own schedule, so new events can take a few hours to appear. Some Google Workspace admins disable the secret address.

**Quotes:** edit `renderer/quotes.txt`, one `text | author` per line. Lines starting with `#` are ignored. The same quote shows all day, cut at 3 lines.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Bottom line on the Kindle says "can't reach the server" | Check the renderer is running, the Kindle is on Wi-Fi, `server.txt` has the right address, and the firewall allows the port on private networks |
| Start dashboard does nothing | Plug in over USB and read `extensions/dashboard/dashboard.log` |
| "Calendar unavailable" | Check `ics_url`. The renderer's console/log shows the error with the URL redacted |
| Footer says "offline: showing saved data" | The machine running the renderer lost internet. It retries every `retry_after_failure_min` minutes |
| Termux prints nothing after `start.sh` | Read `~/kindle-dashboard/dash.log` |
| Clock shows the wrong time | Set `timezone` / city `tz` to IANA names such as `Europe/London` |

## Known limitations

- Tested only on a **Kindle 4 non-touch, firmware 4.1.4**.
- The clock is drawn from frames downloaded at the last sync. If the server is unreachable for longer than `clock_margin_min` past the next sync, the clock stops and the screen says so. The Kindle's own clock is corrected from the server at every sync.
- While the dashboard runs the Kindle is suspended, so no button works. To exit, press Power, then Home within 30 seconds.
- The Kindle 4 can't do modern HTTPS, so the image travels over plain HTTP on your LAN. Keep the server off the public internet (no port forwarding). See [SECURITY.md](SECURITY.md).
- The Home-key exit depends on `waitforkey` being available. Holding power to restart always works.

## Credits

- Kindle jailbreak and KUAL tooling: the [KindleModding](https://kindlemodding.org/) project and MobileRead community developers.
- Weather and air-quality data: [Open-Meteo](https://open-meteo.com/) (CC BY 4.0; air quality from CAMS). Its free API is for non-commercial use.
- Fonts: [DejaVu](https://dejavu-fonts.github.io/). See `renderer/fonts/LICENSE-DejaVu.txt`.
- Built with help from [Claude](https://claude.ai).

## License

MIT for the code in this repository. See [LICENSE](LICENSE). The bundled DejaVu fonts are under their own licence.

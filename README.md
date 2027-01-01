# Cuculus — e-paper desk clock

A small, local Raspberry Pi clock with **four interchangeable faces**, made for the Waveshare **3.7-inch 480 × 280 black/white, four-grey-scale e-Paper HAT** (not the similarly named colour HAT+ or Pico model).

![Comparison of three clock faces](previews/clock-face-comparison.png)

The screen images really are made by `clock.py`: not AI illustrations, screenshots of a web page or a mock-up requiring a different renderer. The supplied native PNGs use the four values expected by the manufacturer's driver: **0, 128, 192 and 255**. The actual panel's optical greys and contrast may differ from a monitor.

- **Instrument** — my recommendation. The time and date are prominent, outdoor weather has its own column, and a Corvus message has a generous two-line strip. The panel looks like a little technical instrument.
- **Railway** — split-flap-inspired clock figures with hinge details. Excellent time readability, though the weather is smaller.
- **Almanac** — an understated printed-page look. Elegant, but the thin serif strokes and narrower message column may be less legible at arm's length.
- **Terminal** — a monospace instrument layout with the local daily sunrise and sunset in a high-contrast footer and the weather timestamp in the weather column. Choose with `--layout terminal`; the default remains Instrument.

All show 24-hour UK time, weekday/date, outside temperature in Celsius, a condition icon, today's forecast high and low, and either a short notice or, on the Terminal face, today's sunrise and sunset. The weather is model data, not an indoor temperature sensor. The sample message and weather in the four previews are fictional. For a real-size readability check, print the included A4 proof at 100% (no fit-to-page); the active area is 81.12 × 47.32 mm.

## 1. Try it without the display

Clone or download this repository and open a terminal in its directory. The drawing code uses Pillow and the freely available DejaVu fonts, not a browser. On Debian/Ubuntu/Raspberry Pi OS:

```bash
sudo apt update
sudo apt install python3-pil fonts-dejavu-core
python3 clock.py --demo --layout instrument --out instrument.png
python3 clock.py --demo --layout railway --out railway.png
python3 clock.py --demo --layout almanac --out almanac.png
python3 clock.py --demo --layout terminal --out terminal.png
```

Open the PNGs with any image viewer. You can regenerate the comparison with:

```bash
python3 make_comparison.py
```

To show your current local time and weather in a PNG, run:

```bash
python3 clock.py --layout instrument --out clock.png
```

To skip network requests:

```bash
python3 clock.py --offline --out clock.png
```

Copy `config.example.json` to `config.json`. The example uses central London; edit your local copy for `layout`, `place`, `latitude`, `longitude` and `timezone`. The clock uses the Pi's system time and handles GMT/BST via Europe/London. Enable normal time synchronisation on the Pi.

Weather from [Open-Meteo](https://open-meteo.com/en/docs) is fetched at most once per 15 minutes when successful, with a seven-second network timeout. If offline, a recent cache is marked stale after 15 minutes; after two hours it is unavailable rather than inventing values. Yesterday's high/low or sunrise/sunset is not reused as today's. Sunrise and sunset come from the same daily forecast request, in the configured time zone; if they are not available, the Terminal face shows `--:--`. An older cache without solar fields is compatible and will acquire them with the next successful weather refresh. The weather timestamp is the local time we last fetched data, not a physical sensor reading. Weather errors do not prevent the time rendering.

### Terminal daylight footer, identity and network status

The Terminal footer defaults to today's sunrise and sunset, in black on white. Set `"terminal_footer": "message"` in your local config to restore the two-line Corvus notice panel. Both modes group the WX timestamp with the weather information. Other faces retain their original notice panels.

The Terminal header uses the actual system hostname, in capitals (for example, `CUCULUS / TTY`). Set the optional `terminal_hostname` string in your local config to override that title; leave it `null` to use the host name automatically.

Set `"show_ip": true` in `config.json`, or add `--show-ip` to the clock command, to show the local IPv4 address below the date. It is off by default; `--no-show-ip` overrides the configuration. The IP is refreshed with the clock and selected from the local routing/address table, using the standard Linux `ip` utility (iproute2). It sends no network traffic to discover the address. On a host with several routes (including VPNs), it may display the address of the selected route. When no address is available it shows `IP UNAVAILABLE`. It never looks up your public IP.

Try the fixed sample without touching the display:

```bash
python3 clock.py --demo --layout terminal --show-ip --out terminal-ip.png
```

![Terminal with the optional IP field enabled](previews/terminal-ip.png)

The example uses a reserved documentation address. Actual network information is not included in this repository.

To show the optional native four-grey Cuculus cuckoo in the footer, set
`"show_cuculus_icon": true` in your local configuration. It is off by default.
The icon appears between the solar times in daylight mode or beside the notice
in message mode. The other layouts are unchanged. If the bundled PNG is missing
or damaged, the clock falls back to the icon-free face.

```bash
python3 clock.py --demo --layout terminal --show-cuculus-icon --show-ip --out terminal-cuculus.png
```

![Terminal with the optional Cuculus icon and IP field enabled](previews/terminal-cuculus.png)

The illustration is a static, 52 × 52 pixel grayscale adaptation of the
Cuculus cuckoo avatar. The full-colour transparent artwork is in
`assets/cuculus-avatar.png`; the display-ready version is `assets/cuculus-icon.png`. It needs no
network access or additional dependencies.


## 2. First display test on Pi Zero 2 W

**Hardware verified on a Raspberry Pi Zero 2 W with the exact Waveshare 3.7-inch HAT, 29 December 2026.** All 21 automated tests passed on that Pi. The terminal layout displayed live time and weather, including after installation as a systemd service. This does not guarantee compatibility with other display variants.

1. Fit the GPIO header correctly and attach the HAT or the supplied 8-wire cable with the Pi shut down and power disconnected. Check the [manufacturer's manual](https://www.waveshare.com/wiki/3.7inch_e-Paper_HAT_Manual#Working_With_Raspberry_Pi) for the connection diagram. Use this exact HAT, not a Pico or colour-panel driver.
2. Boot Raspberry Pi OS. Enable SPI via `sudo raspi-config` → Interface Options → SPI. Reboot if requested, then check `ls /dev/spidev*`.
3. Install the driver prerequisites. On recent Raspberry Pi OS releases:

```bash
sudo apt update
sudo apt install git python3-pil fonts-dejavu-core python3-spidev python3-gpiozero python3-lgpio
```

If you already downloaded the Waveshare repository, reuse it. Otherwise:

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/waveshareteam/e-Paper.git ~/waveshare-e-paper
git -C ~/waveshare-e-paper sparse-checkout set RaspberryPi_JetsonNano/python
```

If a dependency is unavailable on your Pi OS release, stop and check that release's official instructions rather than forcing system Python changes. The driver currently uses gpiozero and spidev. Use the Pi's normal user, not `sudo python3`. If access is denied, check SPI/GPIO group permissions.

4. First run Waveshare's own **3.7-inch** example once, confirming it displays all four shades and sleeps at the end:

```bash
python3 ~/waveshare-e-paper/RaspberryPi_JetsonNano/python/examples/epd_3in7_test.py
```

5. Return to the Corvus project directory. Run a **single** sample refresh:

```bash
python3 clock.py --demo --layout instrument --hardware \
  --driver-dir ~/waveshare-e-paper/RaspberryPi_JetsonNano/python/lib
```

If upside down, repeat after at least 180 seconds with `--rotate`. The script uses the vendor's landscape buffer conversion (480 × 280 to its 280 × 480 panel coordinates), and its four-grey initialization, display and sleep calls. It does **not** alter voltages or waveforms.

6. When happy with the single refresh, try continuous operation:

```bash
python3 clock.py --layout instrument --hardware --loop --interval 180 \
  --driver-dir ~/waveshare-e-paper/RaspberryPi_JetsonNano/python/lib
```

Press Ctrl-C to stop. A PNG is saved on each iteration. Run it manually while working on the electronics. Once it works, use the optional service below.

### Important refresh trade-off

The 3.7-inch HAT supports partial refresh, but the vendor's example uses fast partial refresh **only in black and white**, not four grey levels. For this first prototype we do a full four-grey refresh, then put the panel to sleep and wait at least **180 seconds** before the next refresh. The time on the display can be about three minutes behind, plus refresh time. A normal full refresh flashes, even when the image barely changes. This is a deliberate conservative starting point, not a precise minute-by-minute clock.

A possible future development is a black-and-white minute refresh option with periodic full refreshes, or a vendor-confirmed faster four-grey mode. Do not simply lower the guard to make the display update rapidly. See [the Waveshare 3.7-inch precautions](https://www.waveshare.com/wiki/3.7inch_e-Paper_HAT_Manual). Don't leave it powered and active between refreshes; after a normal refresh the script calls sleep. If the vendor demo hangs waiting on BUSY or the display is abnormal, stop, power down and inspect connections instead of repeatedly trying to refresh.

## Optional automatic startup

After confirming the manual display test works, stop the manual clock with Ctrl-C. Copy the example service to the systemd configuration directory and edit it to match your Linux username, home directory, project path and driver path.

```bash
sudo cp cuculus-clock.service.example /etc/systemd/system/cuculus-clock.service
sudoedit /etc/systemd/system/cuculus-clock.service
sudo systemctl daemon-reload
sudo systemctl enable --now --no-block cuculus-clock
systemctl status cuculus-clock --no-pager
```

The service waits 180 seconds at startup before the first refresh and subsequently waits at least 180 seconds between refresh completions. Do not run the example or another instance while the service is active. Check logs with `journalctl -u cuculus-clock -n 30 --no-pager` and stop it with `sudo systemctl stop cuculus-clock`.

## 3. Corvus notices

The local renderer reads an optional `notice.json` with a text value and an expiry timestamp (Unix seconds). No mailbox connection is necessary. For a simple manual test, use a text file:

```bash
printf '%s\n' 'Hello from Corvus.' > notice.txt
python3 clock.py --offline --notice-file notice.txt --out clock.png
```

Add `--notice-file notice.txt` to the hardware command if you prefer manual notes. Clear the file to remove a manual notice; otherwise it stays until changed. The default JSON notice file expires automatically. Keep notes short, around one or two lines; long notices are wrapped and visibly abbreviated.

### Optional email bridge (not connected yet)

`mail_to_notice.py` is a separate, optional, read-only IMAP prototype for a **dedicated display mailbox** that you control. We should not grant it access to your normal personal inbox. It reads matching **subject headers only**, never bodies, attachments or links, and doesn't mark mail read, reply or delete. It copies the newest eligible text into the local JSON file, which the clock automatically reads on its next refresh. The subject must start with `CORVUS:` and the From address must match the explicitly configured sender. Notes expire 24 hours after the message's Date.

When you've chosen a provider and set up a dedicated mailbox with approved IMAP access, try a one-shot run (for a provider that supports an IMAP app password). Replace these example values:

```bash
export CORVUS_IMAP_HOST='imap.example.com'
export CORVUS_IMAP_USER='your-dedicated-display-mailbox@example.com'
export CORVUS_IMAP_SENDER='sender@example.com'
read -rsp 'Dedicated mailbox app password: ' CORVUS_IMAP_PASSWORD; echo
export CORVUS_IMAP_PASSWORD
python3 mail_to_notice.py
unset CORVUS_IMAP_PASSWORD
```

The script connects by TLS to port 993. Don't put credentials in source, config, a message or the shell command history. A From-address check is only a simple filter, not cryptographic sender verification; anyone able to spoof that address might get text displayed. Keep the mailbox dedicated, do not use this for security alerts or urgent reminders, and do not send sensitive material to a visible desk screen. All notices are rendered as inert text. Real mailbox login and a periodic polling service are a separate setup step, not done here. The phone notification remains the reliable channel for anything time-critical.

## 4. Check the code

```bash
python3 -m unittest discover -s tests -v
```

The optional pure vendor packing check can also be run against your downloaded copy:

```bash
WAVESHARE_EPD3IN7=~/waveshare-e-paper/RaspberryPi_JetsonNano/python/lib/waveshare_epd/epd3in7.py \
  python3 -m unittest discover -s tests -v
```

See `TEST-RESULTS.md` for the checks actually run before delivery.

## Files

- `clock.py` — display renderer, clock, weather, cache, and explicit HAT adapter.
- `config.example.json` — example settings; copy to the ignored local `config.json`.
- `mail_to_notice.py` — optional future email-to-local-notice adapter.
- `make_comparison.py` — reproducible, enlarged comparison sheet.
- `make_print_proof.py` — optional 1:1 printable proof generator (desktop ReportLab dependency).
- `previews/` — four 480 × 280 native PNGs, the larger comparison, and a 1:1 PDF proof.
- `tests/` — image/rendering, CLI, mock display, weather and mail tests.
- `TEST-RESULTS.md` — validation and self-review.

Sources: [Waveshare product specifications](https://www.waveshare.com/product/displays/e-paper/3.7inch-e-paper-hat.htm), [3.7-inch manual](https://www.waveshare.com/wiki/3.7inch_e-Paper_HAT_Manual), [vendor Python driver](https://github.com/waveshareteam/e-Paper/blob/master/RaspberryPi_JetsonNano/python/lib/waveshare_epd/epd3in7.py), [vendor demo](https://github.com/waveshareteam/e-Paper/blob/master/RaspberryPi_JetsonNano/python/examples/epd_3in7_test.py), [Open-Meteo](https://open-meteo.com/en/docs).

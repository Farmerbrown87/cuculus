#!/usr/bin/env python3
"""Corvus desk clock. Render to PNG or explicitly refresh a Waveshare 3.7-inch HAT."""
from __future__ import annotations

import argparse
import calendar
import json
import logging
import math
import signal
import socket
import subprocess
from ipaddress import IPv4Address
import sys
import tempfile
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageFilter

WIDTH, HEIGHT = 480, 280
WHITE, LIGHT, DARK, BLACK = 255, 192, 128, 0
PALETTE = (BLACK, DARK, LIGHT, WHITE)
LAYOUTS = ("instrument", "railway", "almanac", "terminal")
ROOT = Path(__file__).resolve().parent
LOG = logging.getLogger("corvus-clock")
FONTS = {
    "sans": "DejaVuSans.ttf",
    "bold": "DejaVuSans-Bold.ttf",
    "mono": "DejaVuSansMono.ttf",
    "monobold": "DejaVuSansMono-Bold.ttf",
    "serif": "DejaVuSerif.ttf",
    "serifbold": "DejaVuSerif-Bold.ttf",
}
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
MIN_REFRESH = 180
WEATHER_TTL = 900
MAX_WEATHER_AGE = 7200

@dataclass(frozen=True)
class Weather:
    temp: Optional[float] = None
    low: Optional[float] = None
    high: Optional[float] = None
    code: Optional[int] = None
    is_day: bool = True
    fetched: float = 0
    stale: bool = False
    sunrise: Optional[str] = None
    sunset: Optional[str] = None
    solar_date: Optional[str] = None

    @property
    def condition(self) -> str:
        code = self.code
        if code == 0:
            return "Clear" if self.is_day else "Clear night"
        if code in (1, 2):
            return "Partly cloudy"
        if code == 3:
            return "Overcast"
        if code in (45, 48):
            return "Fog"
        if code in (51, 53, 55, 56, 57):
            return "Drizzle"
        if code in (61, 63, 65, 66, 67, 80, 81, 82):
            return "Rain" if code < 80 else "Showers"
        if code in (71, 73, 75, 77, 85, 86):
            return "Snow"
        if code in (95, 96, 99):
            return "Thunder"
        return "Unavailable"

    @property
    def temperature(self) -> str:
        return "—" if self.temp is None else f"{round(self.temp)}°C"

    @property
    def range_text(self) -> str:
        if self.low is None or self.high is None:
            return "H —  L —"
        return f"H {self.high:.0f}°  L {self.low:.0f}°"


def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as stream:
        obj = json.load(stream)
    if not isinstance(obj, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return obj


def write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # NamedTemporaryFile creates an owner-only file and avoids predictable
    # temporary filenames; replacement cannot expose a half-written notice.
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=path.name+".", delete=False) as stream:
            tmp = Path(stream.name)
            json.dump(data, stream, ensure_ascii=False)
        tmp.replace(path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def valid_number(value, minimum=-100, maximum=100):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Invalid weather value")
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError("Weather value out of range")
    return float(value)


def solar_time(daily: dict, key: str, day: Optional[str]) -> Optional[str]:
    """Parse local ISO-8601 times from Open-Meteo; missing/polar values are OK."""
    try:
        value = daily[key][0]
        if not isinstance(value, str) or "T" not in value:
            return None
        stamp = datetime.fromisoformat(value)
        if stamp.date().isoformat() == day:
            return stamp.strftime("%H:%M")
    except (KeyError, IndexError, TypeError, ValueError):
        pass
    return None


def wx_from_api(obj: dict, fetched: float) -> Weather:
    current, daily = obj["current"], obj["daily"]
    code = current["weather_code"]
    if not isinstance(code, int) or isinstance(code, bool) or not 0 <= code <= 99:
        raise ValueError("Invalid weather code")
    is_day = current["is_day"]
    if is_day not in (0, 1):
        raise ValueError("Invalid day/night value")
    day = daily.get("time", [None])[0]
    return Weather(
        temp=valid_number(current["temperature_2m"]),
        low=valid_number(daily["temperature_2m_min"][0]),
        high=valid_number(daily["temperature_2m_max"][0]),
        code=code, is_day=bool(is_day), fetched=fetched,
        sunrise=solar_time(daily, "sunrise", day),
        sunset=solar_time(daily, "sunset", day), solar_date=day,
    )


def fetch_weather(cfg: dict, cache: Path, *, offline=False, now=None) -> Weather:
    """Public town-level Open-Meteo request, with fresh/stale bounded cache."""
    now = time.time() if now is None else now
    location = [
        valid_number(cfg.get("latitude", 51.51), -90, 90),
        valid_number(cfg.get("longitude", -0.13), -180, 180),
        cfg.get("timezone", "Europe/London"),
    ]
    previous = None
    try:
        saved = read_json(cache)
        stamp = valid_number(saved["fetched"], 0, 1e11)
        if saved["location"] == location and 0 <= now - stamp <= MAX_WEATHER_AGE:
            previous = wx_from_api(saved["data"], stamp)
            today = datetime.fromtimestamp(now, ZoneInfo(location[2])).date().isoformat()
            cached_day = saved["data"]["daily"].get("time", [""])[0]
            if cached_day != today:
                # Yesterday's forecast range must not be labelled as today's.
                previous = replace(previous, low=None, high=None, sunrise=None, sunset=None, solar_date=None)
            elif now - stamp < WEATHER_TTL:
                return previous
    except (FileNotFoundError, OSError, KeyError, TypeError, ValueError, IndexError):
        pass
    if not offline:
        params = urlencode({
            "latitude": location[0], "longitude": location[1],
            "current": "temperature_2m,weather_code,is_day",
            "daily": "temperature_2m_max,temperature_2m_min,sunrise,sunset",
            "temperature_unit": "celsius", "forecast_days": 1,
            "timezone": location[2],
        })
        try:
            with urlopen("https://api.open-meteo.com/v1/forecast?" + params, timeout=7) as response:
                data = json.loads(response.read(128000))
            wx = wx_from_api(data, now)
            try:
                write_json_atomic(cache, {"location": location, "fetched": now, "data": data})
            except OSError as exc:
                LOG.warning("Could not save weather cache: %s", exc)
            return wx
        except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
            LOG.warning("Weather unavailable: %s", exc)
    if previous:
        return replace(previous, stale=True)
    return Weather()


def safe_text(value: str, limit: int = 512) -> str:
    """Notice is plain text, never HTML, code or a shell command."""
    return " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())[:limit]


def read_notice(path: Path, now: float) -> str:
    """Plain text for manual notes, or atomic JSON from an optional mail bridge."""
    try:
        if path.suffix.lower() == ".json":
            notice = read_json(path)
            expiry = float(notice.get("expires_at", 0))
            if not math.isfinite(expiry) or expiry <= now or not isinstance(notice.get("text"), str):
                return ""
            return safe_text(notice["text"])
        with path.open(encoding="utf-8") as stream:
            return safe_text(stream.read(2048))
    except (OSError, ValueError, TypeError):
        return ""


@lru_cache(maxsize=256)
def font(style, size):
    path = FONT_DIR / FONTS[style]
    if not path.is_file():
        raise RuntimeError(f"Missing {path}. Install fonts-dejavu-core.")
    return ImageFont.truetype(str(path), size)


def trim(draw, text, f, width):
    if draw.textlength(text, font=f) <= width:
        return text
    while text and draw.textlength(text + "…", font=f) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def draw_fit(d, text, box, size, *, style="sans", fill=BLACK, min_size=12, align="left"):
    x, y, w, h = box
    f = font(style, size)
    while size > min_size:
        b = d.textbbox((0, 0), text, font=f)
        if d.textlength(text, font=f) <= w and b[3] - b[1] <= h:
            break
        size -= 1
        f = font(style, size)
    text = trim(d, text, f, w)
    b = d.textbbox((0, 0), text, font=f)
    tw, th = b[2] - b[0], b[3] - b[1]
    offset = 0 if align == "left" else (w - tw) / 2 if align == "center" else w - tw
    d.text((round(x + offset - b[0]), round(y + (h - th)/2 - b[1])),
           text, font=f, fill=fill)


def wrap_notice(d, text, box, *, size=17, lines=2, fill=BLACK, style="sans"):
    x, y, w, h = box
    f = font(style, size)
    words = text.split()
    output, current = [], ""
    for word in words:
        attempt = (current + " " + word).strip()
        if d.textlength(attempt, font=f) <= w:
            current = attempt
        else:
            if current:
                output.append(current)
            if len(output) >= lines:
                output[-1] = trim(d, output[-1] + "…", f, w)
                break
            # A single long URL or word is abbreviated, not allowed to overflow.
            current = trim(d, word, f, w)
    else:
        if current:
            output.append(current)
    output = output[:lines]
    for i, line in enumerate(output):
        draw_fit(d, line, (x, y+i*h//lines, w, h//lines), size, fill=fill, min_size=size, style=style)
    return output


def weather_icon(d, x, y, kind, *, s=1.0):
    """48 x 36 design-unit vector icons, drawn from simple primitives."""
    def p(*values):
        return tuple(round((x if i % 2 == 0 else y) + v*s) for i, v in enumerate(values))
    stroke = max(2, round(2*s))
    def line(coords, fill=BLACK, width=stroke):
        d.line(p(*coords), fill=fill, width=width)
    def ellipse(coords, fill=WHITE, outline=BLACK):
        d.ellipse(p(*coords), fill=fill, outline=outline, width=stroke)
    def sun(cx=22, cy=16, r=8):
        ellipse((cx-r,cy-r,cx+r,cy+r), LIGHT)
        for angle in range(0,360,45):
            a = math.radians(angle)
            line((cx+12*math.cos(a),cy+12*math.sin(a),cx+16*math.cos(a),cy+16*math.sin(a)))
    def cloud(fill=LIGHT):
        # Union the lobes first, then outline the silhouette. This avoids
        # overlapping semicircular outlines showing through the cloud.
        mask = Image.new("L", (round(50*s), round(40*s)), 0)
        md = ImageDraw.Draw(mask)
        def scale(coords):
            return tuple(round(v*s) for v in coords)
        md.ellipse(scale((7,14,25,28)), fill=255)
        md.ellipse(scale((16,6,35,28)), fill=255)
        md.ellipse(scale((29,13,44,28)), fill=255)
        md.rounded_rectangle(scale((7,19,44,29)), radius=max(2,round(5*s)), fill=255)
        border = mask.filter(ImageFilter.MaxFilter(2*stroke+1))
        d.bitmap((x,y),border, fill=BLACK)
        d.bitmap((x,y),mask, fill=fill)
    if kind == "Clear":
        sun()
    elif kind == "Clear night":
        ellipse((12,3,38,29), DARK)
        d.ellipse(p(21,0,40,23), fill=WHITE)
        ellipse((38,3,42,7), BLACK, BLACK)
    elif kind == "Partly cloudy":
        sun(14,12,6)
        cloud()
    elif kind == "Overcast":
        cloud(DARK)
    elif kind in ("Rain","Showers","Drizzle","Thunder","Snow"):
        cloud(LIGHT)
        if kind == "Snow":
            for cx in (14,25,36):
                line((cx-2,33,cx+2,33))
                line((cx,31,cx,35))
        elif kind == "Thunder":
            d.polygon([p(26,25),p(19,34),p(25,34),p(22,40),p(35,28),p(28,28)],fill=BLACK)
        else:
            for cx in (14,25,36):
                line((cx,31,cx-3,36))
    elif kind == "Fog":
        for i in range(3):
            line((7,10+8*i,41,10+8*i), DARK if i == 1 else BLACK)
    else:
        line((13,19,35,19), DARK)


def date_parts(now):
    weekday = calendar.day_name[now.weekday()]
    month = calendar.month_abbr[now.month]
    return weekday, f"{now.day:02} {month} {now.year}"


def weather_status(wx, now):
    if wx.temp is None:
        return "WX OFFLINE"
    stamp = datetime.fromtimestamp(wx.fetched, tz=now.tzinfo).strftime("%H:%M") if wx.fetched else "—"
    return ("WX STALE " if wx.stale else "WX ") + stamp


def terminal_hostname(override=None, *, demo=False):
    """Use the device's host name, or an explicitly configured display name."""
    if override is not None and (not isinstance(override, str) or not safe_text(override)):
        raise ValueError("terminal_hostname must be non-empty text or null")
    name = override if override is not None else ("CUCULUS" if demo else socket.gethostname())
    return safe_text(name, 63).upper() or "HOST"


def local_ipv4():
    """Read the kernel's routing table; no packet, DNS lookup or public-IP service."""
    try:
        result = subprocess.run(
            ["ip", "-j", "-4", "route", "get", "192.0.2.1"],
            capture_output=True, text=True, check=True, timeout=2,
        )
        rows = json.loads(result.stdout)
        if rows:
            address = IPv4Address(rows[0]["prefsrc"])
            if not (address.is_loopback or address.is_unspecified or address.is_multicast):
                return str(address)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, IndexError):
        pass
    # An isolated LAN may have no default route. Prefer physical network interfaces.
    try:
        result = subprocess.run(
            ["ip", "-j", "-4", "address", "show", "up", "scope", "global"],
            capture_output=True, text=True, check=True, timeout=2,
        )
        rows = json.loads(result.stdout)
        for row in sorted(rows, key=lambda row: not row.get("ifname", "").startswith(("eth", "en", "wl"))):
            for addr in row.get("addr_info", []):
                address = IPv4Address(addr["local"])
                if not (address.is_loopback or address.is_unspecified or address.is_multicast):
                    return str(address)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, IndexError):
        pass
    return None


def instrument(d, now, wx, notice, place, demo, *, monospace=False, hostname="CUCULUS", ip_address=None, terminal_footer="daylight", show_cuculus_icon=False):
    weekday, date = date_parts(now)
    # Keep / TTY visible even when the hostname is unusually long.
    if monospace:
        label_font = font("monobold", 15)
        name = trim(d, hostname, label_font, 235 - d.textlength("  /  TTY", font=label_font))
        title = f"{name}  /  TTY"
    else:
        title = "CORVUS  /  01"
    draw_fit(d, title, (15,9,235,18), 15, style="monobold")
    draw_fit(d, place.upper(), (255,9,210,18), 14, style="mono", align="right")
    d.line((15,34,465,34), fill=BLACK, width=2)
    d.line((321,45,321,195), fill=DARK, width=2)
    draw_fit(d, now.strftime("%H:%M"), (12,43,302,91), 100, style="monobold" if monospace else "bold")
    draw_fit(d, weekday.upper(), (16,141,296,21), 19, style="monobold")
    draw_fit(d, date.upper(), (16,167,296,25), 23, style="mono")
    if monospace and ip_address is not None:
        draw_fit(d, "IP " + ip_address, (16,192,296,14), 13, style="mono")
    weather_icon(d, 371,40,wx.condition,s=1.03)
    draw_fit(d, wx.temperature, (333,83,132,55), 51, style="monobold" if monospace else "bold", align="center")
    draw_fit(d, wx.condition, (330,142,137,21), 16, style="monobold" if monospace else "bold", align="center")
    draw_fit(d, wx.range_text, (328,169,139,19), 15, style="mono", align="center")
    status = "DEMO" if demo else weather_status(wx, now)
    d.rectangle((0,208,479,279), fill=WHITE if monospace else LIGHT)
    d.rectangle((0,208,479,211), fill=BLACK)
    if monospace:
        draw_fit(d, status, (329,190,137,15), 12, style="mono", align="center")
        if terminal_footer == "daylight":
            day_matches = wx.solar_date == now.date().isoformat()
            if show_cuculus_icon:
                columns = ((15,198,"SUNRISE",wx.sunrise), (267,198,"SUNSET",wx.sunset))
            else:
                d.line((240,220,240,268), fill=BLACK, width=1)
                columns = ((15,212,"SUNRISE",wx.sunrise), (253,212,"SUNSET",wx.sunset))
            for x, width, label, value in columns:
                draw_fit(d,label,(x,216,width,16),15,style="monobold",align="center")
                draw_fit(d,value if day_matches and value else "--:--",
                         (x,235,width,36),32,style="monobold",align="center")
            return
    draw_fit(d,"CORVUS / MESSAGE",(15,216,230,14),13,style="monobold")
    if not monospace:
        draw_fit(d,status,(273,216,192,14),13,style="mono",align="right")
    notice_width = 389 if monospace and show_cuculus_icon else 450
    wrap_notice(d, ("> " if monospace else "") + (notice or "No new messages."), (15,234,notice_width,39), size=17 if monospace else 18, lines=2, style="mono" if monospace else "sans")


def terminal(d, now, wx, notice, place, demo, *, hostname="CUCULUS", ip_address=None, terminal_footer="daylight", show_cuculus_icon=False):
    instrument(d, now, wx, notice, place, demo, monospace=True,
               hostname=hostname, ip_address=ip_address, terminal_footer=terminal_footer,
               show_cuculus_icon=show_cuculus_icon)


def railway(d, now, wx, notice, place, demo):
    weekday, date = date_parts(now)
    draw_fit(d,"CORVUS  /  02",(15,9,210,17),14,style="monobold")
    draw_fit(d,place.upper(),(235,9,230,17),14,style="mono",align="right")
    for x, digits in ((15, now.strftime("%H")), (253, now.strftime("%M"))):
        d.rounded_rectangle((x,32,x+211,136),radius=5,fill=BLACK)
        draw_fit(d,digits,(x+6,36,199,96),105,style="monobold",fill=WHITE,align="center")
        # Little hinge marks give the suggestion of a split-flap mechanism.
        for y in (82,):
            d.rectangle((x+1,y,x+4,y+3),fill=DARK)
            d.rectangle((x+207,y,x+210,y+3),fill=DARK)
    for y in (74,99):
        d.rectangle((234,y,244,y+10),fill=BLACK)
    d.line((15,145,465,145),fill=DARK,width=2)
    draw_fit(d,weekday.upper(),(15,153,230,19),17,style="monobold")
    draw_fit(d,date.upper(),(15,176,230,24),22,style="mono")
    weather_icon(d,244,154,wx.condition,s=0.84)
    draw_fit(d,wx.temperature,(292,151,89,38),32,style="bold",align="center")
    draw_fit(d,"H —" if wx.high is None else f"H {wx.high:.0f}°",(385,152,80,17),14,style="mono",align="right")
    draw_fit(d,"L —" if wx.low is None else f"L {wx.low:.0f}°",(385,170,80,17),14,style="mono",align="right")
    draw_fit(d,wx.condition,(249,190,133,24),16,style="bold")
    status = "DEMO" if demo else ("WX STALE" if wx.stale else "WX OFF" if wx.temp is None else weather_status(wx,now))
    draw_fit(d,status,(383,190,82,24),11,style="mono",align="right")
    d.rectangle((15,221,465,266),outline=BLACK,width=2)
    d.rectangle((15,221,100,266),fill=BLACK)
    draw_fit(d,"CORVUS",(20,224,75,19),13,style="monobold",fill=WHITE,align="center")
    draw_fit(d,"MESSAGE",(20,243,75,18),11,style="mono",fill=WHITE,align="center")
    wrap_notice(d,notice or "No new messages.",(108,224,349,39),size=17,lines=2)
    # A separate line below the message is deliberately avoided: the display is small.


def almanac(d, now, wx, notice, place, demo):
    weekday, date = date_parts(now)
    draw_fit(d,"THE CORVUS ALMANAC",(15,7,283,20),16,style="serifbold")
    draw_fit(d,place,(306,7,159,20),15,style="serif",align="right")
    d.line((15,31,465,31),fill=BLACK,width=2)
    draw_fit(d,now.strftime("%H:%M"),(20,37,440,104),120,style="serif",align="center")
    draw_fit(d,f"{weekday}, {date}",(15,140,450,27),24,style="serif",align="center")
    d.line((15,175,465,175),fill=BLACK,width=2)
    d.line((198,186,198,266),fill=DARK,width=2)
    weather_icon(d,13,190,wx.condition,s=0.95)
    draw_fit(d,wx.temperature,(69,185,117,47),46,style="serifbold",align="center")
    draw_fit(d,wx.condition,(15,234,171,21),16,style="bold",align="center")
    draw_fit(d,wx.range_text,(15,256,171,15),13,style="mono",align="center")
    draw_fit(d,"FROM CORVUS",(211,185,252,17),14,style="monobold")
    wrap_notice(d,notice or "No new messages.",(211,206,253,48),size=17,lines=2)
    draw_fit(d,"DEMO" if demo else weather_status(wx,now),(211,256,253,15),13,style="mono")


@lru_cache(maxsize=1)
def cuculus_icon():
    """Bundled native-resolution avatar, exactly the panel's four greys."""
    with Image.open(ROOT / "assets" / "cuculus-icon.png") as source:
        if source.size != (52, 52) or source.mode != "L":
            raise ValueError("Cuculus icon must be a 52x52 grayscale PNG")
        if not set(source.tobytes()) <= set(PALETTE):
            raise ValueError("Cuculus icon has unsupported greys")
        return source.copy()


def render(layout, now, wx, notice="", place="London", demo=False, *, hostname="CUCULUS", ip_address=None, terminal_footer="daylight", show_cuculus_icon=False):
    if layout not in LAYOUTS:
        raise ValueError("Unknown layout")
    image = Image.new("L", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(image)
    args = (draw, now, wx, safe_text(notice), safe_text(place,80), demo)
    if layout == "terminal":
        if terminal_footer not in ("daylight", "message"):
            raise ValueError("terminal_footer must be daylight or message")
        if not isinstance(show_cuculus_icon, bool):
            raise ValueError("show_cuculus_icon must be true or false")
        icon = None
        if show_cuculus_icon:
            try:
                icon = cuculus_icon()
            except (OSError, ValueError) as exc:
                LOG.warning("Cuculus icon unavailable: %s", exc)
        terminal(*args, hostname=safe_text(hostname,63).upper(), ip_address=ip_address,
                 terminal_footer=terminal_footer, show_cuculus_icon=icon is not None)
        if icon is not None:
            image.paste(icon, (214 if terminal_footer == "daylight" else 414, 219))
    else:
        {"instrument":instrument,"railway":railway,"almanac":almanac}[layout](*args)
    # The Waveshare 3.7-inch driver's four exact input tones are
    # 0x00, 0x80, 0xC0 and 0xFF. No dither or out-of-range greys.
    lookup = [min(PALETTE, key=lambda grey: abs(grey-v)) for v in range(256)]
    return image.point(lookup)


def show_panel(image, driver_dir: Optional[Path], *, rotate=False):
    """One four-grey refresh followed by sleep. No implicit hardware calls."""
    if image.size != (WIDTH, HEIGHT) or image.mode != "L":
        raise ValueError("Expected a 480×280 grayscale frame")
    if driver_dir is not None:
        if not (driver_dir / "waveshare_epd" / "epd3in7.py").is_file():
            raise RuntimeError("Driver directory must contain waveshare_epd/epd3in7.py")
        if str(driver_dir) not in sys.path:
            sys.path.insert(0, str(driver_dir))
    try:
        from waveshare_epd import epd3in7
    except ImportError as exc:
        raise RuntimeError("Waveshare driver not available; see README.md") from exc
    epd = epd3in7.EPD()
    if (epd.width, epd.height) != (280,480):
        raise RuntimeError("Incorrect driver dimensions; expected epd3in7 (280×480)")
    if rotate:
        image = image.transpose(Image.Transpose.ROTATE_180)
    initialized = False
    try:
        if epd.init(0) != 0:
            raise RuntimeError("Waveshare init(0) failed")
        initialized = True
        data = epd.getbuffer_4Gray(image)
        if len(data) != WIDTH * HEIGHT // 4:
            raise RuntimeError("Unexpected 4-grey buffer size")
        epd.display_4Gray(data)
    finally:
        if initialized:
            try:
                epd.sleep()
            except Exception:
                # If the sleep command fails, try powering off the HAT.
                epd3in7.epdconfig.module_exit()
                raise
        else:
            epd3in7.epdconfig.module_exit()


def demo_data(tz):
    now = datetime(2026,12,26,14,27,tzinfo=tz)
    wx = Weather(7,3,8,2,True,now.timestamp(), sunrise="08:06", sunset="16:06",
                 solar_date=now.date().isoformat())
    return now,wx,"A quiet afternoon. Time for a cup of tea."


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT/"config.json")
    parser.add_argument("--layout", choices=LAYOUTS)
    parser.add_argument("--show-ip", action=argparse.BooleanOptionalAction, default=None,
                        help="Show local IPv4 address on the terminal face")
    parser.add_argument("--show-cuculus-icon", action=argparse.BooleanOptionalAction, default=None,
                        help="Show the optional cuckoo avatar on the terminal face")
    parser.add_argument("--out", type=Path, default=ROOT/"clock.png")
    parser.add_argument("--demo", action="store_true", help="Fixed sample data; no network")
    parser.add_argument("--offline", action="store_true", help="No weather API calls")
    parser.add_argument("--hardware", action="store_true", help="Explicitly enable the physical panel")
    parser.add_argument("--driver-dir", type=Path, help="Waveshare python/lib directory")
    parser.add_argument("--rotate", action="store_true", help="Rotate physical panel 180 degrees")
    parser.add_argument("--loop", action="store_true", help="Keep refreshing")
    parser.add_argument("--interval", type=int, default=180, help="Seconds between refresh completions (min 180)")
    parser.add_argument("--notice-file", type=Path, default=ROOT/"notice.json")
    parser.add_argument("--cache", type=Path, default=ROOT/"weather-cache.json")
    args = parser.parse_args(argv)
    if args.interval < MIN_REFRESH:
        parser.error("Use at least 180 seconds between full four-grey refreshes")
    if args.demo and args.loop:
        parser.error("Demo is a fixed single image; do not loop it")
    try:
        cfg = read_json(args.config) if args.config.is_file() else {}
        tz = ZoneInfo(cfg.get("timezone", "Europe/London"))
        layout = args.layout or cfg.get("layout", "instrument")
        place = cfg.get("place", "London")
        if not isinstance(place,str):
            raise ValueError("place must be text")
        hostname = terminal_hostname(cfg.get("terminal_hostname"), demo=args.demo) if layout == "terminal" else "CUCULUS"
        show_ip = cfg.get("show_ip", False) if args.show_ip is None else args.show_ip
        if not isinstance(show_ip, bool):
            raise ValueError("show_ip must be true or false")
        terminal_footer = cfg.get("terminal_footer", "daylight")
        if terminal_footer not in ("daylight", "message"):
            raise ValueError("terminal_footer must be daylight or message")
        show_icon = cfg.get("show_cuculus_icon", False) if args.show_cuculus_icon is None else args.show_cuculus_icon
        if not isinstance(show_icon, bool):
            raise ValueError("show_cuculus_icon must be true or false")
        while True:
            if args.demo:
                now,wx,notice = demo_data(tz)
            else:
                wx = fetch_weather(cfg,args.cache,offline=args.offline)
                # Time sampled after the network request; weather delays do not
                # unnecessarily age the displayed time.
                now = datetime.now(tz)
                notice = read_notice(args.notice_file, now.timestamp())
            ip_address = None
            if layout == "terminal" and show_ip:
                ip_address = "192.0.2.42" if args.demo else (local_ipv4() or "UNAVAILABLE")
            image = render(layout,now,wx,notice,place,args.demo,hostname=hostname,
                           ip_address=ip_address,terminal_footer=terminal_footer,show_cuculus_icon=show_icon)
            args.out.parent.mkdir(parents=True,exist_ok=True)
            image.save(args.out)
            if args.hardware:
                show_panel(image,args.driver_dir,rotate=args.rotate)
            LOG.info("Rendered %s at %s to %s",layout,now.isoformat(),args.out)
            if not args.loop:
                break
            time.sleep(args.interval)
        return 0
    except KeyboardInterrupt:
        LOG.info("Stopped")
        return 0
    except (OSError,RuntimeError,ValueError,TypeError,KeyError) as exc:
        LOG.error("%s",exc)
        return 1


def stop_on_term(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop_on_term)
    logging.basicConfig(level=logging.INFO,format="%(levelname)s: %(message)s")
    raise SystemExit(main())

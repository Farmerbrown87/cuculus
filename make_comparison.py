#!/usr/bin/env python3
"""Regenerate the four actual screen PNGs, plus an enlarged comparison sheet."""
from pathlib import Path
from PIL import Image, ImageDraw
from clock import font, demo_data, render
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
out_dir = BASE / "previews"
out_dir.mkdir(exist_ok=True)
faces = [
    ("01  Instrument", "Scientific instrument · strongest glanceability", "instrument"),
    ("02  Railway", "Split-flap inspired · bold and mechanical", "railway"),
    ("03  Almanac", "Printed type · quieter, more traditional", "almanac"),
    ("04  Terminal", "Instrument layout · monospace throughout", "terminal"),
]
now,weather,notice=demo_data(ZoneInfo("Europe/London"))
out=Image.new("RGB",(1040,2572),"#e5e4df")
d=ImageDraw.Draw(out)
d.text((40,24),"CORVUS / DESK CLOCK",font=font("bold",30),fill="#171717")
d.text((40,64),"Four faces. One 480 × 280 four-grey e-paper panel. Example data.",
       font=font("sans",19),fill="#303030")
for i,(name,subtitle,layout) in enumerate(faces):
    y=109+i*612
    d.text((40,y),name,font=font("bold",23),fill="#181818")
    d.text((1000,y+4),subtitle,font=font("sans",17),fill="#353535",anchor="ra")
    im=render(layout,now,weather,notice,demo=True)
    im.save(out_dir/(layout+".png"))
    out.paste(im.resize((960,560),Image.Resampling.NEAREST).convert("RGB"),(40,y+35))
    d.rectangle((39,y+34,1000,y+595),outline="#646464")
out.save(out_dir/"clock-face-comparison.png")
# Additional opt-in Terminal example with a reserved documentation IP.
render("terminal",now,weather,notice,demo=True,ip_address="192.0.2.42").save(out_dir/"terminal-ip.png")

# Optional icon preview; both features are opt-in.
render("terminal",now,weather,notice,demo=True,ip_address="192.0.2.42",
       show_cuculus_icon=True).save(out_dir/"terminal-cuculus.png")

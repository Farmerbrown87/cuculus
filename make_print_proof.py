#!/usr/bin/env python3
"""Optional actual-size print proof; needs reportlab on a desktop computer."""
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.lib.colors import HexColor, black

root=Path(__file__).resolve().parent
out=root/"previews"/"clock-faces-actual-size.pdf"
c=canvas.Canvas(str(out),pagesize=A4,pageCompression=1)
c.setTitle("Corvus clock faces - actual-size proof")
w_page,h_page=A4
x=18*mm

def text(x,y,s,size=10,bold=False):
    c.setFillColor(black)
    c.setFont("Helvetica-Bold" if bold else "Helvetica",size)
    c.drawString(x,y,s)

text(x,h_page-19*mm,"CORVUS / DESK CLOCK",20,True)
text(x,h_page-26*mm,"Actual-size paper proof  |  Waveshare 3.7-inch HAT",11)
text(x,h_page-32*mm,"Print at 100% / actual size (no fit-to-page). Check the scale bar below.",10)
entries=[
 ("01  Instrument","instrument",["Recommended starting face.","Large time, separate weather column,","and generous space for short notices."]),
 ("02  Railway","railway",["Split-flap inspired.","Very legible reversed time digits;","weather is more compact."]),
 ("03  Almanac","almanac",["An understated printed-page look.","The serif digits and smaller notice","are best judged at this real scale."]),
 ("04  Terminal","terminal",["Instrument with monospace fonts.","A prompt-style message strip.","Fixed-width clock digits and text."]),
]
for i,(label,name,notes) in enumerate(entries):
    top=h_page-(42+56*i)*mm
    y=top-47.32*mm
    pw,ph=81.12*mm,47.32*mm
    c.drawImage(ImageReader(str(root/"previews"/f"{name}.png")),x,y,width=pw,height=ph,mask=None)
    c.setLineWidth(.4)
    c.setStrokeColor(HexColor("#737373"))
    c.rect(x,y,pw,ph,stroke=1,fill=0)
    text(x+88*mm,top-3*mm,label,12,True)
    text(x+88*mm,top-12*mm,"81.12 × 47.32 mm display area",10,True)
    for j,line in enumerate(notes):
        text(x+88*mm,top-(20+6*j)*mm,line,10)
c.setStrokeColor(black)
y=20*mm
c.setLineWidth(0.8)
c.line(x,y,x+50*mm,y)
c.line(x,y-1.5*mm,x,y+1.5*mm)
c.line(x+50*mm,y-1.5*mm,x+50*mm,y+1.5*mm)
text(x,y-6*mm,"50 mm",9)
text(x+62*mm,y+1*mm,"Example data. Ink tones are approximate; the real panel",9)
text(x+62*mm,y-3.5*mm,"is reflective, and contrast changes with light.",9)
c.showPage()
c.save()
print(out)

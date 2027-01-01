"""Optional check using the exact installed Waveshare pure pixel-packing code.

Run with WAVESHARE_EPD3IN7=/path/to/epd3in7.py. The test extracts only the
pure getbuffer_4Gray method; it never imports or initializes GPIO.
"""
import ast
import logging
import os
from pathlib import Path
import unittest
from types import SimpleNamespace
from PIL import Image
import clock

SOURCE = os.getenv("WAVESHARE_EPD3IN7")

@unittest.skipUnless(SOURCE,"Optional: set WAVESHARE_EPD3IN7 to the vendor driver path")
class VendorBufferTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(Path(SOURCE).read_text(encoding="utf-8"))
        epd = next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=="EPD")
        method=next(node for node in epd.body if isinstance(node,ast.FunctionDef) and node.name=="getbuffer_4Gray")
        namespace={"logger":logging.getLogger("vendor-test")}
        exec(compile(ast.Module(body=[method],type_ignores=[]),SOURCE,"exec"),namespace)
        self.pack=namespace["getbuffer_4Gray"]
        self.stub=SimpleNamespace(width=280,height=480)

    def test_exact_palette_distinguishes_all_four_greys_in_landscape(self):
        # For each group of four pixels along landscape Y, the driver rotates
        # them into panel X. Its 00 01 10 11 codes should pack as 0x1B.
        im = Image.new("L",(480,280))
        pixels=im.load()
        for y in range(280):
            for x in range(480):
                pixels[x,y]=clock.PALETTE[y%4]
        data=self.pack(self.stub,im)
        self.assertEqual(len(data),33600)
        self.assertEqual(set(data),{0x1B})

    def test_landscape_orientation_at_four_corners(self):
        im=Image.new("L",(480,280),255)
        # landscape (x,y) maps to panel (y,479-x).
        im.putpixel((0,0),0)
        im.putpixel((479,279),0)
        data=self.pack(self.stub,im)
        self.assertEqual(data[479*70],0x3F)
        self.assertEqual(data[69],0xFC)
        self.assertEqual(sum(b!=0xff for b in data),2)

    def test_rendered_frames_pack_to_expected_size(self):
        now,wx,notice=clock.demo_data(clock.ZoneInfo("Europe/London"))
        for layout in clock.LAYOUTS:
            im=clock.render(layout,now,wx,notice,demo=True)
            data=self.pack(self.stub,im)
            self.assertEqual(len(data),33600)
            self.assertGreater(len(set(data)),4)


    def test_optional_cuckoo_frames_pack_to_expected_size(self):
        now,wx,notice=clock.demo_data(clock.ZoneInfo("Europe/London"))
        for mode in ("daylight","message"):
            im=clock.render("terminal",now,wx,notice,demo=True,
                            terminal_footer=mode,show_cuculus_icon=True)
            data=self.pack(self.stub,im)
            self.assertEqual(len(data),33600)
            self.assertGreater(len(set(data)),4)

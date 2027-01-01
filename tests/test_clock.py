import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from PIL import Image, ImageChops
import clock
import mail_to_notice as mail

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026,12,26,14,27,tzinfo=ZoneInfo("Europe/London"))
STAMP = NOW.timestamp()
CFG = {"latitude":51.51,"longitude":-0.13,"timezone":"Europe/London"}
API = {
    "current": {"temperature_2m": 7.2, "weather_code": 2, "is_day": 1},
    "daily": {"time":["2026-12-26"],"temperature_2m_min":[3.1],"temperature_2m_max":[8.2],
              "sunrise":["2026-12-26T08:06"],"sunset":["2026-12-26T16:06"]},
}
SENDER = mail.DEFAULT_SENDER

class RendererTests(unittest.TestCase):
    def test_exact_palette_and_shape(self):
        now,wx,notice = clock.demo_data(NOW.tzinfo)
        for layout in clock.LAYOUTS:
            with self.subTest(layout=layout):
                im=clock.render(layout,now,wx,notice,demo=True)
                self.assertEqual(im.size,(480,280))
                self.assertEqual(im.mode,"L")
                self.assertEqual(set(im.tobytes()),{0,128,192,255})

    def test_edges_and_all_conditions(self):
        scenarios = [
            (datetime(2026,9,30,23,59,tzinfo=NOW.tzinfo),"A very long label for a town in the Isle of Wight", ""),
            (datetime(2026,1,5,0,0,tzinfo=NOW.tzinfo),"Newport","OneVeryLongWord"*50),
            (datetime(2026,12,26,9,8,tzinfo=NOW.tzinfo),"Isle of Wight","Lots of words "*60),
        ]
        for layout in clock.LAYOUTS:
            for now,place,notice in scenarios:
                for code in (0,1,2,3,45,51,61,71,80,95,99,None):
                    wx=clock.Weather(-12.8,-16,-5,code,False,STAMP,True) if code is not None else clock.Weather()
                    im=clock.render(layout,now,wx,notice,place)
                    self.assertEqual(im.size,(480,280))
                    self.assertLessEqual(set(im.tobytes()),set(clock.PALETTE))

    def test_cli_generates_each_face(self):
        with tempfile.TemporaryDirectory() as tmp:
            for layout in clock.LAYOUTS:
                out=Path(tmp)/f"{layout}.png"
                result=subprocess.run([sys.executable,str(ROOT/"clock.py"),"--demo","--layout",layout,
                                       "--out",str(out)],capture_output=True,timeout=15)
                self.assertEqual(result.returncode,0,result.stderr)
                with Image.open(out) as im:
                    self.assertEqual(im.size,(480,280))

    def test_cli_rejects_fast_full_refresh(self):
        result=subprocess.run([sys.executable,str(ROOT/"clock.py"),"--demo","--interval","60"],
                              capture_output=True,timeout=15)
        self.assertEqual(result.returncode,2)
        self.assertIn(b"180 seconds",result.stderr)

    def test_cli_offline_no_mail_or_gpio(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"offline.png"
            result=subprocess.run([sys.executable,str(ROOT/"clock.py"),"--offline",
                                   "--cache",str(Path(tmp)/"missing.json"),"--out",str(out)],
                                  capture_output=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertTrue(out.is_file())

    def test_dst(self):
        utc=datetime(2026,7,1,12,0,tzinfo=timezone.utc)
        self.assertEqual(utc.astimezone(ZoneInfo("Europe/London")).strftime("%H:%M"),"13:00")

class DaylightTests(unittest.TestCase):
    def test_terminal_daylight_footer_and_weather_status(self):
        wx=clock.wx_from_api(API,STAMP)
        with patch("clock.draw_fit", wraps=clock.draw_fit) as draw:
            image=clock.render("terminal",NOW,wx,"Hidden message")
        calls={call.args[1]:call.args[2] for call in draw.call_args_list}
        for label in ("SUNRISE","SUNSET","08:06","16:06"):
            self.assertGreaterEqual(calls[label][1],212)
        self.assertLess(calls["WX 14:27"][1],208)
        self.assertNotIn("CORVUS / MESSAGE",calls)
        self.assertEqual(image.getpixel((0,212)),clock.WHITE)
        self.assertEqual(image.size,(480,280))
        self.assertEqual(set(image.tobytes()),set(clock.PALETTE))

    def test_terminal_message_option(self):
        wx=clock.wx_from_api(API,STAMP)
        with patch("clock.draw_fit", wraps=clock.draw_fit) as draw:
            image=clock.render("terminal",NOW,wx,"Hello from Corvus",terminal_footer="message")
        labels=[call.args[1] for call in draw.call_args_list]
        self.assertIn("CORVUS / MESSAGE",labels)
        self.assertIn("> Hello from Corvus",labels)
        self.assertNotIn("SUNRISE",labels)
        self.assertEqual(image.getpixel((0,212)),clock.WHITE)

    def test_invalid_or_missing_solar_data_including_old_cache(self):
        for invalid in ({}, {"sunrise":[None],"sunset":["bad"]},
                        {"sunrise":["2026-12-25T08:06"],"sunset":["2026-12-27T16:06"]}):
            old = {"current":API["current"],"daily":{
                k:v for k,v in API["daily"].items() if k not in ("sunrise","sunset")}}
            old["daily"].update(invalid)
            wx=clock.wx_from_api(old,STAMP)
            self.assertIsNone(wx.sunrise)
            self.assertIsNone(wx.sunset)
            self.assertEqual(wx.temperature,"7°C")

    def test_solar_data_not_rendered_the_next_day(self):
        wx=clock.wx_from_api(API,STAMP)
        tomorrow=NOW.replace(day=27,hour=0,minute=0)
        with patch("clock.draw_fit", wraps=clock.draw_fit) as draw:
            clock.render("terminal",tomorrow,wx)
        labels=[call.args[1] for call in draw.call_args_list]
        self.assertEqual(labels.count("--:--"),2)
        self.assertNotIn("08:06",labels)

    def test_summer_solar_times_stay_local(self):
        data={"current":API["current"],"daily":{**API["daily"],"time":["2027-07-01"],
              "sunrise":["2027-07-01T04:55"],"sunset":["2027-07-01T21:19"]}}
        now=datetime(2027,7,1,12,tzinfo=NOW.tzinfo)
        wx=clock.wx_from_api(data,now.timestamp())
        self.assertEqual((wx.sunrise,wx.sunset),("04:55","21:19"))
        with patch("clock.draw_fit", wraps=clock.draw_fit) as draw:
            clock.render("terminal",now,wx)
        labels=[call.args[1] for call in draw.call_args_list]
        self.assertIn("04:55",labels)
        self.assertIn("21:19",labels)

    def test_cli_footer_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=Path(tmp)/"config.json"
            a,b=Path(tmp)/"a.png",Path(tmp)/"b.png"
            for out,settings in [(a,{}),(b,{"terminal_footer":"message"})]:
                cfg.write_text(json.dumps(settings))
                result=subprocess.run([sys.executable,str(ROOT/"clock.py"),"--config",str(cfg),
                    "--demo","--layout","terminal","--out",str(out)],capture_output=True,timeout=15)
                self.assertEqual(result.returncode,0,result.stderr)
            self.assertNotEqual(a.read_bytes(),b.read_bytes())
            cfg.write_text(json.dumps({"terminal_footer":"invalid"}))
            result=subprocess.run([sys.executable,str(ROOT/"clock.py"),"--config",str(cfg),
                "--demo","--layout","terminal","--out",str(a)],capture_output=True,timeout=15)
            self.assertEqual(result.returncode,1)
            self.assertIn(b"terminal_footer",result.stderr)

class CuculusIconTests(unittest.TestCase):
    def test_asset_native_dimensions_and_exact_palette(self):
        icon=clock.cuculus_icon()
        self.assertEqual(icon.size,(52,52))
        self.assertEqual(icon.mode,"L")
        self.assertEqual(set(icon.tobytes()),set(clock.PALETTE))

    def test_default_off_and_footer_only_for_both_modes(self):
        now,wx,notice=clock.demo_data(NOW.tzinfo)
        for mode in ("daylight","message"):
            with self.subTest(mode=mode):
                baseline=clock.render("terminal",now,wx,notice,terminal_footer=mode)
                self.assertEqual(baseline.tobytes(),clock.render("terminal",now,wx,notice,
                    terminal_footer=mode,show_cuculus_icon=False).tobytes())
                changed=clock.render("terminal",now,wx,notice,terminal_footer=mode,show_cuculus_icon=True)
                self.assertNotEqual(baseline.tobytes(),changed.tobytes())
                self.assertGreaterEqual(ImageChops.difference(baseline,changed).getbbox()[1],212)
                x=214 if mode=="daylight" else 414
                self.assertEqual(changed.crop((x,219,x+52,271)).tobytes(),clock.cuculus_icon().tobytes())
                self.assertEqual(changed.size,(480,280))
                self.assertEqual(set(changed.tobytes()),set(clock.PALETTE))
        for layout in ("instrument","railway","almanac"):
            self.assertEqual(clock.render(layout,now,wx,notice).tobytes(),
                clock.render(layout,now,wx,notice,show_cuculus_icon=True).tobytes())

    @patch("clock.cuculus_icon",side_effect=OSError("missing"))
    def test_missing_icon_does_not_stop_clock(self,mock):
        now,wx,notice=clock.demo_data(NOW.tzinfo)
        with self.assertLogs("corvus-clock",level="WARNING"):
            frame=clock.render("terminal",now,wx,notice,show_cuculus_icon=True)
        self.assertEqual(frame.tobytes(),clock.render("terminal",now,wx,notice).tobytes())

    def test_cli_config_and_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=Path(tmp)/"config.json"
            cfg.write_text(json.dumps({"show_cuculus_icon":True}))
            on,off=Path(tmp)/"on.png",Path(tmp)/"off.png"
            for out,extra in [(on,[]),(off,["--no-show-cuculus-icon"])]:
                run=subprocess.run([sys.executable,str(ROOT/"clock.py"),"--config",str(cfg),
                    "--demo","--layout","terminal","--out",str(out),*extra],
                    capture_output=True,timeout=15)
                self.assertEqual(run.returncode,0,run.stderr)
            self.assertNotEqual(on.read_bytes(),off.read_bytes())
            cfg.write_text(json.dumps({"show_cuculus_icon":False}))
            override=Path(tmp)/"override.png"
            run=subprocess.run([sys.executable,str(ROOT/"clock.py"),"--config",str(cfg),
                "--demo","--layout","terminal","--out",str(override),"--show-cuculus-icon"],
                capture_output=True,timeout=15)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertEqual(override.read_bytes(),on.read_bytes())

class TerminalIdentityTests(unittest.TestCase):
    @patch("clock.socket.gethostname", return_value="smart-pi")
    def test_hostname_default_and_override(self, gethostname):
        self.assertEqual(clock.terminal_hostname(), "SMART-PI")
        self.assertEqual(clock.terminal_hostname("override"), "OVERRIDE")
        self.assertEqual(clock.terminal_hostname(demo=True), "CUCULUS")
        with self.assertRaises(ValueError):
            clock.terminal_hostname(123)

    @patch("clock.subprocess.run")
    def test_local_address_route_and_fallback(self, run):
        run.return_value.stdout = '[{"prefsrc":"192.0.2.42"}]'
        self.assertEqual(clock.local_ipv4(), "192.0.2.42")
        run.side_effect = [
            subprocess.CalledProcessError(2, "ip"),
            SimpleNamespace(stdout='[{"ifname":"wlan0","addr_info":[{"local":"192.0.2.43"}]}]'),
        ]
        self.assertEqual(clock.local_ipv4(), "192.0.2.43")
        run.side_effect = FileNotFoundError()
        self.assertIsNone(clock.local_ipv4())

    def test_identity_render_only_changes_terminal_fields(self):
        now,wx,notice=clock.demo_data(NOW.tzinfo)
        baseline=clock.render("terminal",now,wx,notice)
        altered=clock.render("terminal",now,wx,notice,hostname="SMART-PI")
        self.assertNotEqual(baseline.tobytes(),altered.tobytes())
        self.assertLessEqual(ImageChops.difference(baseline,altered).getbbox()[3],27)
        with_ip=clock.render("terminal",now,wx,notice,ip_address="192.0.2.42")
        bbox=ImageChops.difference(baseline,with_ip).getbbox()
        self.assertGreaterEqual(bbox[1],192)
        self.assertLessEqual(bbox[3],206)
        self.assertEqual(set(with_ip.tobytes()),set(clock.PALETTE))
        for face in ("instrument","railway","almanac"):
            self.assertEqual(clock.render(face,now,wx,notice).tobytes(),
                             clock.render(face,now,wx,notice,hostname="OTHER",ip_address="192.0.2.42").tobytes())

    def test_cli_demo_ip_and_hide(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg=Path(tmp)/"config.json"
            cfg.write_text(json.dumps({"show_ip":True,"terminal_hostname":"TEST-PI"}))
            enabled=Path(tmp)/"with.png"
            disabled=Path(tmp)/"without.png"
            for out,extra in [(enabled,[]),(disabled,["--no-show-ip"])]:
                result=subprocess.run([sys.executable,str(ROOT/"clock.py"),"--config",str(cfg),
                    "--demo","--layout","terminal","--out",str(out),*extra],
                    capture_output=True,timeout=15)
                self.assertEqual(result.returncode,0,result.stderr)
            self.assertNotEqual(enabled.read_bytes(),disabled.read_bytes())

class WeatherTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cache=Path(self.tmp.name)/"wx.json"
    def tearDown(self):
        self.tmp.cleanup()

    @patch("clock.urlopen")
    def test_live_response_parsed_and_cached(self,open_url):
        open_url.return_value.__enter__.return_value.read.return_value=json.dumps(API).encode()
        wx=clock.fetch_weather(CFG,self.cache,now=STAMP)
        self.assertEqual(wx.temperature,"7°C")
        self.assertEqual(wx.condition,"Partly cloudy")
        self.assertEqual(wx.range_text,"H 8°  L 3°")
        self.assertEqual((wx.sunrise, wx.sunset, wx.solar_date),("08:06","16:06","2026-12-26"))
        self.assertIn("daily=temperature_2m_max%2Ctemperature_2m_min%2Csunrise%2Csunset",open_url.call_args.args[0])
        self.assertIn("current=temperature_2m%2Cweather_code%2Cis_day",open_url.call_args.args[0])
        self.assertTrue(self.cache.exists())
        self.assertEqual(clock.fetch_weather(CFG,self.cache,now=STAMP+60),wx)
        self.assertEqual(open_url.call_count,1)

    def set_cache(self,stamp=STAMP):
        clock.write_json_atomic(self.cache,{"location":[51.51,-0.13,"Europe/London"],"fetched":stamp,"data":API})

    @patch("clock.urlopen",side_effect=OSError("offline"))
    def test_stale_then_expired(self,mock):
        self.set_cache()
        wx=clock.fetch_weather(CFG,self.cache,now=STAMP+901)
        self.assertTrue(wx.stale)
        self.assertEqual(wx.temperature,"7°C")
        self.assertEqual((wx.sunrise,wx.sunset),("08:06","16:06"))
        wx=clock.fetch_weather(CFG,self.cache,now=STAMP+7201)
        self.assertIsNone(wx.temp)

    @patch("clock.urlopen")
    def test_offline_no_network_and_no_wrong_location(self,mock):
        self.set_cache()
        wx=clock.fetch_weather({**CFG,"latitude":51},self.cache,offline=True,now=STAMP)
        self.assertIsNone(wx.temp)
        mock.assert_not_called()

    @patch("clock.urlopen")
    def test_cross_midnight_drops_yesterday_range(self,mock):
        before=datetime(2026,12,26,23,58,tzinfo=NOW.tzinfo).timestamp()
        self.set_cache(before)
        wx=clock.fetch_weather(CFG,self.cache,offline=True,now=before+180)
        self.assertTrue(wx.stale)
        self.assertIsNone(wx.high)
        self.assertIsNone(wx.low)
        self.assertIsNone(wx.sunrise)
        self.assertIsNone(wx.sunset)
        mock.assert_not_called()

    @patch("clock.urlopen")
    def test_malformed_response(self,open_url):
        open_url.return_value.__enter__.return_value.read.return_value=b'{"error":true}'
        wx=clock.fetch_weather(CFG,self.cache,now=STAMP)
        self.assertIsNone(wx.temp)
        self.assertFalse(self.cache.exists())

class NoticeTests(unittest.TestCase):
    def make_header(self,sender=SENDER,subject="CORVUS: A nice cup of tea",stamp=STAMP):
        return (f"From: {sender}\r\nSubject: {subject}\r\nDate: "
                +format_datetime(datetime.fromtimestamp(stamp,timezone.utc))+"\r\n\r\n").encode()
    def test_mail_notice_filter(self):
        note=mail.extract_notice(self.make_header(),SENDER,STAMP)
        self.assertEqual(note["text"],"A nice cup of tea")
        self.assertEqual(note["expires_at"],STAMP+86400)
        for raw in (self.make_header(sender="stranger@example.com"),
                    self.make_header(subject="Unrelated"),
                    self.make_header(stamp=STAMP-86401),
                    self.make_header(stamp=STAMP+601)):
            self.assertIsNone(mail.extract_notice(raw,SENDER,STAMP))

    def test_notice_file_expiry_and_plain_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"notice.json"
            clock.write_json_atomic(p,{"text":"Hello\n  world","expires_at":STAMP+60})
            self.assertEqual(clock.read_notice(p,STAMP),"Hello world")
            self.assertEqual(clock.read_notice(p,STAMP+61),"")
            p.write_text("broken",encoding="utf-8")
            self.assertEqual(clock.read_notice(p,STAMP),"")
            txt=Path(tmp)/"notice.txt"
            txt.write_text("A manual note",encoding="utf-8")
            self.assertEqual(clock.read_notice(txt,STAMP),"A manual note")

    def test_imap_uses_readonly_and_peek(self):
        client=MagicMock()
        client.select.return_value=("OK",[b"1"])
        client.uid.side_effect=[("OK",[b"1"]),("OK",[(b"1",self.make_header())])]
        self.assertEqual(mail.find_notice(client,SENDER,STAMP)["text"],"A nice cup of tea")
        client.select.assert_called_once_with("INBOX",readonly=True)
        self.assertIn("BODY.PEEK",client.uid.call_args_list[1].args[-1])

class MockHardwareTests(unittest.TestCase):
    def mockdriver(self):
        epd=MagicMock()
        epd.width,epd.height=280,480
        epd.init.return_value=0
        epd.getbuffer_4Gray.return_value=bytes(33600)
        driver=SimpleNamespace(EPD=lambda:epd,epdconfig=MagicMock())
        return epd,driver

    def test_hardware_order_and_sleep(self):
        epd,driver=self.mockdriver()
        with patch.dict(sys.modules,{"waveshare_epd":SimpleNamespace(epd3in7=driver)}):
            clock.show_panel(Image.new("L",(480,280),255),None)
        self.assertEqual([call[0] for call in epd.mock_calls],
                         ["init","getbuffer_4Gray","display_4Gray","sleep"])
        epd.init.assert_called_once_with(0)
        self.assertEqual(len(epd.display_4Gray.call_args.args[0]),33600)

    def test_failed_display_still_sleeps(self):
        epd,driver=self.mockdriver()
        epd.display_4Gray.side_effect=OSError("SPI failure")
        with patch.dict(sys.modules,{"waveshare_epd":SimpleNamespace(epd3in7=driver)}):
            with self.assertRaises(OSError):
                clock.show_panel(Image.new("L",(480,280),255),None)
        epd.sleep.assert_called_once()

    def test_wrong_size_fails_before_hardware(self):
        with self.assertRaises(ValueError):
            clock.show_panel(Image.new("L",(280,480),255),None)

    def test_failed_init_powers_off(self):
        epd,driver=self.mockdriver()
        epd.init.return_value=-1
        with patch.dict(sys.modules,{"waveshare_epd":SimpleNamespace(epd3in7=driver)}):
            with self.assertRaises(RuntimeError):
                clock.show_panel(Image.new("L",(480,280),255),None)
        driver.epdconfig.module_exit.assert_called_once()
        epd.display_4Gray.assert_not_called()

if __name__ == "__main__":
    unittest.main()

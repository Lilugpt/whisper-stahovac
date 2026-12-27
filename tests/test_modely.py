# -*- coding: utf-8 -*-
"""Stahování modelu musí přežít výpadek spojení a nikdy nenechat na disku poškozený soubor."""

import hashlib
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from whisper_stahovac import modely

DATA = bytes(range(256)) * 8192  # 2 MB
OTISK = hashlib.sha256(DATA).hexdigest()


class _Server(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    vypadku = 0
    umi_navazat = True
    zadosti: list = []

    def do_GET(self):
        rozsah = self.headers.get("Range")
        type(self).zadosti.append(rozsah)
        od = int(rozsah[6:-1]) if rozsah and self.umi_navazat else 0
        if od >= len(DATA):
            self.send_response(416)
            self.end_headers()
            return
        zbytek = DATA[od:]
        self.send_response(206 if od else 200)
        self.send_header("Content-Length", str(len(zbytek)))
        self.end_headers()
        if type(self).vypadku > 0:
            type(self).vypadku -= 1
            zbytek = zbytek[:600_000]
        self.wfile.write(zbytek)

    def log_message(self, *args):
        pass


class TestStahovaniModelu(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cil = Path(self.tmp.name) / "složka s háčky" / "small.pt"
        self.cast = self.cil.with_name("small.pt.part")
        _Server.vypadku, _Server.umi_navazat, _Server.zadosti = 0, True, []
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.adresa = f"http://127.0.0.1:{server.server_port}/small.pt"

    def stahni(self, **kw):
        modely.stahni_soubor(self.adresa, self.cil, OTISK, cekani=0, **kw)

    def over(self):
        self.assertEqual(self.cil.read_bytes(), DATA)
        self.assertFalse(self.cast.exists())

    def test_navaze_po_vypadcich(self):
        _Server.vypadku = 3
        videno = []
        self.stahni(prubeh=lambda mam, celkem: videno.append((mam, celkem)))
        self.over()
        self.assertEqual(_Server.zadosti, [None, "bytes=600000-", "bytes=1200000-", "bytes=1800000-"])
        self.assertEqual(videno[-1], (len(DATA), len(DATA)))

    def test_server_ktery_neumi_navazat(self):
        _Server.vypadku, _Server.umi_navazat = 1, False
        self.stahni()
        self.over()

    def test_porad_padajici_server_se_nezacykli(self):
        _Server.vypadku, _Server.umi_navazat = 10_000, False
        with self.assertRaises(RuntimeError):
            self.stahni()
        self.assertLessEqual(len(_Server.zadosti), modely.POKUSU + 1)

    def test_poskozeny_soubor_se_stahne_znovu(self):
        self.cil.parent.mkdir(parents=True)
        self.cil.write_bytes(b"x" * len(DATA))
        self.stahni()
        self.over()

    def test_nedotazeny_ze_starsi_verze_se_dotahne(self):
        self.cil.parent.mkdir(parents=True)
        self.cil.write_bytes(DATA[:1_000_000])
        self.stahni()
        self.over()
        self.assertEqual(_Server.zadosti, ["bytes=1000000-"])

    def test_hotovy_soubor_nepotrebuje_internet(self):
        self.cil.parent.mkdir(parents=True)
        self.cil.write_bytes(DATA)
        self.stahni()
        self.assertEqual(_Server.zadosti, [])

    def test_stop_necha_kus_na_priste(self):
        with self.assertRaises(modely.StahovaniZastaveno):
            self.stahni(zastav=lambda: self.cast.is_file())
        self.assertFalse(self.cil.exists())
        self.stahni()
        self.over()

    def test_bez_internetu_srozumitelna_chyba(self):
        with self.assertRaises(RuntimeError) as chyba:
            modely.stahni_soubor("http://127.0.0.1:9/small.pt", self.cil, OTISK, cekani=0)
        self.assertIn("zkontroluj internet", str(chyba.exception))


if __name__ == "__main__":
    unittest.main()

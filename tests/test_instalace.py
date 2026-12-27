# -*- coding: utf-8 -*-
"""Testy první instalace: nic nestahují, hlídají chyby, které se už jednou staly."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import instalace  # noqa: E402
from whisper_stahovac import paths  # noqa: E402


class VyberPyTorche(unittest.TestCase):
    def _indexy(self, **karta):
        with patch.object(instalace, "rekni"):
            return [v[0] for v in instalace.varianty_torch(karta)]

    def test_bez_karty_jen_procesor(self):
        self.assertEqual(self._indexy(), ["cpu"])

    def test_bezna_karta_ma_zalohu_na_procesoru(self):
        self.assertEqual(self._indexy(nazev="RTX 3070", ovladac=620.7, generace=8.6), ["cu126", "cpu"])

    def test_rada_50_potrebuje_novejsi_cuda(self):
        self.assertEqual(self._indexy(nazev="RTX 5070", ovladac=600.0, generace=12.0), ["cu128", "cpu"])

    def test_stary_ovladac_nebo_karta_procesor(self):
        self.assertEqual(self._indexy(nazev="GTX 1060", ovladac=471.0, generace=6.1), ["cpu"])
        self.assertEqual(self._indexy(nazev="GT 710", ovladac=475.0, generace=3.5), ["cpu"])

    def test_neznama_generace_se_zkusi(self):
        self.assertEqual(self._indexy(nazev="?", ovladac=560.0, generace=0.0), ["cu126", "cpu"])


class RychlaKontrola(unittest.TestCase):
    def _stav(self, znacka, chybejici=()):
        with patch.object(instalace, "nacti_znacku", return_value=znacka), \
                patch.object(instalace.importlib.util, "find_spec",
                             side_effect=lambda m: None if m in chybejici else object()):
            return instalace.zkontroluj()

    def test_bez_znacky_se_instaluje(self):
        self.assertEqual(self._stav({}), 1)

    def test_nedokoncena_instalace_neni_v_poradku(self):
        v = instalace.VERZE_INSTALACE
        self.assertEqual(self._stav({"verze": v, "whisper": "ok"}), 0)
        self.assertEqual(self._stav({"verze": v, "whisper": "vynechan"}, ("torch", "whisper")), 0)
        self.assertEqual(self._stav({"verze": v, "whisper": "chybi"}), 3)
        self.assertEqual(self._stav({"verze": v, "whisper": "ok"}, ("torch",)), 3)
        self.assertEqual(self._stav({"verze": v, "whisper": "ok"}, ("deno",)), 1)


class DlouhaCesta(unittest.TestCase):
    def test_prilis_hluboka_slozka_na_windows(self):
        with patch.object(instalace, "WINDOWS", True), \
                patch.object(instalace, "dlouhe_cesty_povolene", return_value=False), \
                patch("pathlib.Path.write_text"), patch("pathlib.Path.unlink"):
            with patch.object(instalace, "SLOZKA", Path("/" + "x" * 120)):
                self.assertIn("hluboko", instalace.zkontroluj_misto())
            with patch.object(instalace, "SLOZKA", Path("/Users/Kamarad/OneDrive/Plocha/Whisper-Stahovac/Whisper-Stahovac")):
                self.assertEqual(instalace.zkontroluj_misto(), "")


class BezKonzole(unittest.TestCase):
    def test_ukazatel_prubehu_nespadne_v_pythonw(self):
        """pythonw.exe nemá stdout ani stderr; stahování modelu Whisperu kvůli tomu na Windows padalo."""
        kod = (
            "import sys, os; vysledek = os.dup(1); sys.stdout = sys.stderr = None\n"
            "import whisper_app, tqdm\n"
            "with tqdm.tqdm(total=2) as t: t.update(1)\n"
            "os.write(vysledek, b'prezilo')\n"
        )
        r = subprocess.run([sys.executable, "-c", kod], cwd=str(ROOT), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout, "prezilo", r.stderr)


class Zamek(unittest.TestCase):
    def test_druha_instalace_se_nepusti(self):
        import tempfile
        with tempfile.TemporaryDirectory() as slozka:
            kod = f"import sys, instalace; sys.prefix = {slozka!r}; print(instalace.zamkni())"
            with patch.object(instalace.sys, "prefix", slozka):
                self.assertTrue(instalace.zamkni())
                druha = subprocess.run([sys.executable, "-c", kod], cwd=str(ROOT), capture_output=True, text=True)
                self.assertEqual(druha.stdout.strip(), "False", druha.stderr)
                instalace._zamek.close()
                treti = subprocess.run([sys.executable, "-c", kod], cwd=str(ROOT), capture_output=True, text=True)
                self.assertEqual(treti.stdout.strip(), "True", treti.stderr)


class PomocnikProYoutube(unittest.TestCase):
    def test_vraci_jen_to_co_opravdu_existuje(self):
        for nazev, nastaveni in paths.get_js_runtimes().items():
            self.assertTrue(Path(nastaveni["path"]).is_file(), nazev)

    def test_aktualizace_bere_yt_dlp_i_s_doplnky(self):
        self.assertIn(("yt-dlp[default,curl-cffi,deno]", "yt_dlp"), paths.AUTO_UPDATE_PACKAGES)
        self.assertIn("yt-dlp[default,curl-cffi,deno]", (ROOT / "requirements.txt").read_text(encoding="utf-8"))


class DavkoveSoubory(unittest.TestCase):
    def test_adresa_bez_procent(self):
        """`call` rozbaluje procenta dvakrát, adresa s %2B by dorazila zkomolená."""
        for radek in (ROOT / "Instalovat_Windows.bat").read_text(encoding="ascii").splitlines():
            if "https://" in radek:
                self.assertNotIn("%2B", radek)

    def test_vsechny_skoky_maji_cil(self):
        import re
        for nazev in ("Spustit.bat", "Instalovat_Windows.bat"):
            text = (ROOT / nazev).read_text(encoding="ascii")
            cile = set(re.findall(r"(?m)^:(\w+)", text))
            self.assertLessEqual(set(re.findall(r"(?:goto|call) :(\w+)", text)), cile, nazev)


if __name__ == "__main__":
    unittest.main()

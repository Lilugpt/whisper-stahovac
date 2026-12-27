# -*- coding: utf-8 -*-
"""Testy přenositelnosti mezi Linuxem a Windows, config.json a absence zbytků LLM kódu."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from whisper_stahovac import downloader, paths, themes


class PortablePathsTests(unittest.TestCase):
    def test_foreign_os_path_detection_both_directions(self):
        # Na Linuxu musí rozpoznat Windows disky
        self.assertTrue(paths.is_foreign_os_path(r"C:\Users\Uzivatel\Desktop\outputs", platform_name="linux"))
        self.assertTrue(paths.is_foreign_os_path("D:/Videa/outputs", platform_name="linux"))
        self.assertFalse(paths.is_foreign_os_path("/home/uzivatel/outputs", platform_name="linux"))
        self.assertFalse(paths.is_foreign_os_path("outputs", platform_name="linux"))

        # Na Windows musí rozpoznat Linux absolutní cesty (ale ne UNC //server/share)
        self.assertTrue(paths.is_foreign_os_path("/home/uzivatel/Plocha/outputs", platform_name="win32"))
        self.assertFalse(paths.is_foreign_os_path("//NAS/media", platform_name="win32"))
        self.assertFalse(paths.is_foreign_os_path(r"C:\Users\Uzivatel\outputs", platform_name="win32"))
        self.assertFalse(paths.is_foreign_os_path("outputs", platform_name="win32"))

    def test_relative_and_foreign_path_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            default_out = app_dir / "outputs"

            # Relativní cesta s POSIX i Windows lomítky se správně vyřeší vůči app_dir
            self.assertEqual(
                paths.resolve_portable_path("outputs/sub", default_out, app_dir=app_dir),
                (app_dir / "outputs" / "sub").resolve(),
            )
            self.assertEqual(
                paths.resolve_portable_path(r"assets\background.jpg", default_out, app_dir=app_dir),
                (app_dir / "assets" / "background.jpg").resolve(),
            )

            # Cizí OS cesta spadne bezpečně na default
            self.assertEqual(
                paths.resolve_portable_path(r"C:\Users\Uzivatel\outputs", default_out, app_dir=app_dir, platform_name="linux"),
                default_out,
            )
            self.assertEqual(
                paths.resolve_portable_path("/home/uzivatel/outputs", default_out, app_dir=app_dir, platform_name="win32"),
                default_out,
            )

    def test_to_portable_path_makes_internal_paths_relative(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp).resolve()
            inner = app_dir / "outputs" / "hudba"
            self.assertEqual(paths.to_portable_path(inner, app_dir=app_dir), "outputs/hudba")

            outside = app_dir.parent / "externi_slozka"
            self.assertEqual(paths.to_portable_path(outside, app_dir=app_dir), str(outside))

    def test_config_roundtrip_stores_relative_paths_and_playlist_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            app_dir = paths.get_app_dir()
            out_inside = app_dir / "outputs"
            data = paths.default_config()
            data["output_dir"] = str(out_inside)
            data["yt_download_playlist"] = True
            data["theme"] = "Neon"

            paths.save_config(data, config_path=cfg_path)
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(raw["output_dir"], "outputs")
            self.assertTrue(raw["yt_download_playlist"])

            loaded = paths.load_config(config_path=cfg_path)
            self.assertEqual(Path(loaded["output_dir"]), out_inside.resolve())
            self.assertTrue(loaded["yt_download_playlist"])
            self.assertEqual(loaded["theme"], "Neon")

    def test_config_with_foreign_paths_falls_back_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            foreign_out = r"C:\Neexistujici\Windows\Cesta" if os.name != "nt" else "/home/neexistujici/cesta"
            foreign_bg = r"C:\Users\x\pic.jpg" if os.name != "nt" else "/home/x/pic.jpg"
            cfg_path.write_text(
                json.dumps({"output_dir": foreign_out, "bg_path": foreign_bg, "last_dir": foreign_out}),
                encoding="utf-8",
            )
            loaded = paths.load_config(config_path=cfg_path)
            self.assertEqual(Path(loaded["output_dir"]), paths.default_output_dir())
            self.assertEqual(loaded["bg_path"], "")
            self.assertEqual(loaded["last_dir"], "")

    def test_no_llm_or_ollama_code_in_package(self):
        pkg_dir = paths.get_app_dir() / "whisper_stahovac"
        forbidden = ("11434", "WhisperAIChatWorker", "dolores-whisper", "gpt-oss", "Modelfile")
        for py_file in pkg_dir.glob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(token, content, f"Nalezen nežádoucí zbytek LLM ({token}) v {py_file.name}")

    def test_ffmpeg_detected(self):
        ffmpeg = paths.get_ffmpeg_exe(refresh=True)
        self.assertTrue(ffmpeg and os.path.isfile(ffmpeg), f"ffmpeg nebyl nalezen: {ffmpeg}")

    def test_get_cli_python_maps_pythonw_to_python_on_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "Scripts"
            scripts.mkdir()
            pyw = scripts / "pythonw.exe"
            py = scripts / "python.exe"
            pyw.write_bytes(b"")
            py.write_bytes(b"")
            with patch.object(sys, "platform", "win32"), patch.object(sys, "executable", str(pyw)):
                self.assertEqual(paths.get_cli_python(), str(py))

    def test_ordered_yt_clients_puts_preferred_first(self):
        ordered = paths.get_ordered_yt_clients("visionos")
        self.assertEqual(ordered[0], "visionos")
        self.assertEqual(set(ordered), set(paths.YT_CLIENTS))
        self.assertEqual(paths.get_ordered_yt_clients("unknown_client"), paths.YT_CLIENTS)
        # Bez naučené cesty musí být první ta, kterou udržuje samo yt-dlp
        self.assertEqual(paths.get_ordered_yt_clients("")[0], "default")

    def test_browser_cookie_tuple(self):
        self.assertIsNone(downloader.browser_cookie_tuple("Žádné"))
        self.assertIsNone(downloader.browser_cookie_tuple(""))
        self.assertEqual(downloader.browser_cookie_tuple("Chrome"), ("chrome",))
        self.assertEqual(downloader.browser_cookie_tuple("Firefox"), ("firefox",))

    def test_stylesheet_quotes_checkmark_url_for_paths_with_spaces(self):
        from PyQt6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])  # bez ní fajfku nejde nakreslit
        css = themes.build_stylesheet()
        self.assertIn('image: url("', css)

    def test_windows_batch_files_have_crlf_and_escaped_title(self):
        app_dir = paths.get_app_dir()
        for name in ("Spustit.bat", "Instalovat_Windows.bat"):
            raw = (app_dir / name).read_bytes()
            self.assertIn(b"\r\n", raw, f"{name} musí mít Windows CRLF konce řádků")
            # Nesmí existovat samotné LF bez předchozího CR
            self.assertNotIn(b"\n", raw.replace(b"\r\n", b""), f"{name} obsahuje smíšené LF řádky")
            text = raw.decode("ascii", errors="strict")
            for line in text.splitlines():
                if line.strip().lower().startswith("title "):
                    self.assertNotIn(" & ", line, f"{name} má neescapovaný & v title: {line}")


if __name__ == "__main__":
    unittest.main()

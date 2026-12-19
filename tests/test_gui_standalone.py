# -*- coding: utf-8 -*-
"""Testy samostatného GUI okna bez LLM chatu a s přenositelným ukládáním nastavení."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QDialog

from whisper_stahovac import main_window, paths, themes


class StandaloneGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_main_window_builds_cleanly_without_llm_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            with patch.object(paths, "get_config_path", return_value=cfg_path), \
                 patch.object(main_window.WhisperWidget, "_start_info_fetch"):
                win = main_window.WhisperMainWindow(enable_auto_update=False)
                try:
                    w = win.widget
                    # Ověření, že neexistují žádné prvky LLM chatu
                    self.assertFalse(hasattr(w, "chat_view"))
                    self.assertFalse(hasattr(w, "txt_chat_input"))
                    self.assertFalse(hasattr(w, "_chat_worker"))

                    # Ověření čistého layoutu bez překrývání jak ve výchozí, tak v minimální velikosti okna
                    win.show()
                    for size in ((1120, 820), (1060, 760)):
                        win.resize(*size)
                        self.app.processEvents()
                        stack_bottom = w.player._stack.y() + w.player._stack.height()
                        self.assertLessEqual(stack_bottom, w.player._btn_play.y(), f"Náhled překryl tlačítka při {size}")
                        self.assertLess(
                            w.btn_start.geometry().right(),
                            w.btn_quality.geometry().left(),
                            f"Překryv btn_start/btn_quality při {size}",
                        )
                        self.assertLess(
                            w.btn_quality.geometry().right(),
                            w.btn_stop.geometry().left(),
                            f"Překryv btn_quality/btn_stop při {size}",
                        )

                    # Přidání 2 URL, odstranění vybrané položky z interaktivní fronty
                    w.add_url("https://www.youtube.com/watch?v=AAAAAAAAAA1")
                    w.add_url("https://www.youtube.com/watch?v=BBBBBBBBBB2")
                    self.assertEqual(len(w.file_list), 2)
                    self.assertEqual(w.file_list_widget.count(), 2)
                    self.assertTrue(w.btn_quality.isEnabled())

                    w.file_list_widget.item(0).setSelected(True)
                    self.assertTrue(w.btn_remove_selected.isEnabled())
                    w.remove_selected_items()
                    self.assertEqual(w.file_list, ["YT:https://www.youtube.com/watch?v=BBBBBBBBBB2"])

                    # Nastavení playlistu, cookies, preferovaného klienta a motivu -> persistuje se
                    w.chk_playlist.setChecked(True)
                    w.combo_cookies.setCurrentText("Firefox")
                    w._on_yt_client_succeeded("visionos")
                    w.apply_theme_by_name("Neon")
                    self.assertEqual(themes.CURRENT_THEME, "Neon")
                    w.save_settings()

                    saved = paths.load_config(config_path=cfg_path)
                    self.assertEqual(saved["theme"], "Neon")
                    self.assertTrue(saved["yt_download_playlist"])
                    self.assertEqual(saved["cookies_browser"], "Firefox")
                    self.assertEqual(saved["preferred_yt_client"], "visionos")
                finally:
                    win.close()
                    self.app.processEvents()

    def test_updater_offline_does_not_mark_last_update_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            with patch.object(paths, "get_config_path", return_value=cfg_path):
                win = main_window.WhisperMainWindow(enable_auto_update=False)
                try:
                    w = win.widget
                    w._on_updater_checked(False)
                    self.assertEqual(w.config.get("last_update_check", ""), "")
                    w._on_updater_checked(True)
                    self.assertTrue(bool(w.config.get("last_update_check")))
                finally:
                    win.close()
                    self.app.processEvents()

    def test_quality_dialog_updates_running_worker_without_spawning_second(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            with patch.object(paths, "get_config_path", return_value=cfg_path), \
                 patch.object(main_window.WhisperWidget, "_start_info_fetch"):
                win = main_window.WhisperMainWindow(enable_auto_update=False)
                try:
                    w = win.widget
                    w.add_url("https://www.youtube.com/watch?v=test123")

                    class DummyRunningWorker:
                        def __init__(self):
                            self.updated = None

                        def isRunning(self):
                            return True

                        def set_url_formats(self, mapping):
                            self.updated = dict(mapping)

                    dummy_worker = DummyRunningWorker()
                    w.worker = dummy_worker

                    with patch.object(main_window, "BatchQualityDialog") as dlg_cls, \
                         patch.object(w, "start_transcribe") as start_mock:
                        dlg = dlg_cls.return_value
                        dlg.exec.return_value = QDialog.DialogCode.Accepted
                        dlg.result_formats = {"https://www.youtube.com/watch?v=test123": "bestvideo[height<=720]+bestaudio"}
                        dlg.result_output = ""
                        w._open_quality_dialog()

                        start_mock.assert_not_called()
                        self.assertEqual(
                            dummy_worker.updated,
                            {"https://www.youtube.com/watch?v=test123": "bestvideo[height<=720]+bestaudio"},
                        )
                finally:
                    w.worker = None
                    win.close()
                    self.app.processEvents()

    def test_start_info_fetch_uses_cache_without_spawning_thread(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            with patch.object(paths, "get_config_path", return_value=cfg_path):
                win = main_window.WhisperMainWindow(enable_auto_update=False)
                try:
                    w = win.widget
                    url = "https://www.youtube.com/watch?v=cached123"
                    w._info_cache[url] = {"title": "Cached Title", "uploader": "Chan", "duration": 90}
                    with patch.object(main_window, "InfoFetchThread") as fetch_cls:
                        w._start_info_fetch(url)
                        fetch_cls.assert_not_called()
                    self.assertEqual(w.thumb_title_label.text(), "Cached Title")
                finally:
                    win.close()
                    self.app.processEvents()

    def test_gallery_clear_history_clears_player_and_persists_without_deleting_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "config.json"
            out_dir = tmp_path / "outputs"
            sub = out_dir / "Demo_Clip"
            sub.mkdir(parents=True)
            clip = sub / "audio.mp3"
            clip.write_bytes(b"demo-audio")
            cfg_path.write_text(f'{{"output_dir": "{out_dir.as_posix()}"}}', encoding="utf-8")

            with patch.object(paths, "get_config_path", return_value=cfg_path):
                win = main_window.WhisperMainWindow(enable_auto_update=False)
                try:
                    w = win.widget
                    w.gallery.set_folder(out_dir)
                    self.assertEqual(len(w.gallery._tiles), 1)

                    w.player.add_media(str(clip), "Demo")
                    w.thumb_title_label.setText("Nějaký název")
                    self.assertEqual(len(w.player._items), 1)

                    w.gallery._btn_clear_history.click()
                    self.app.processEvents()

                    # Soubor na disku zůstal, ale přehrávač i historie jsou čisté a čas je uložený v configu
                    self.assertTrue(clip.is_file())
                    self.assertEqual(len(w.player._items), 0)
                    self.assertEqual(len(w.gallery._tiles), 0)
                    self.assertEqual(w.thumb_title_label.text(), "Zadej URL nebo přetáhni média...")
                    saved = paths.load_config(config_path=cfg_path)
                    self.assertGreater(saved.get("gallery_cleared_at", 0.0), 0.0)
                finally:
                    win.close()
                    self.app.processEvents()


if __name__ == "__main__":
    unittest.main()

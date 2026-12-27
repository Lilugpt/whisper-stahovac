# -*- coding: utf-8 -*-
"""Regresní testy multi-přehrávače, prohlížeče médií a stahovacího enginu (bez sítě a modelu)."""

import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QItemSelectionModel, QUrl, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QStyle, QStyleOptionButton

from whisper_stahovac import downloader, media_player, themes


class PlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.paths = []
        for name in ("first", "second"):
            path = Path(self.tmp.name) / (name + ".wav")
            with wave.open(str(path), "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(8000)
                f.writeframes(b"\0\0" * 32000)
            self.paths.append(str(path))
        self.panel = media_player.MediaPlayerPanel(QLabel("Poster"))
        self.panel.setStyleSheet(themes.build_stylesheet())
        self.panel.resize(650, 330)
        self.panel.show()
        if self.panel._audio is not None:
            self.panel._audio.setMuted(True)
        QTest.qWait(40)

    def tearDown(self):
        self.panel.clear()
        self.panel.close()
        self.panel.deleteLater()
        self.app.processEvents()
        self.tmp.cleanup()

    def wait_for(self, predicate):
        for _ in range(100):
            if predicate():
                return
            QTest.qWait(20)
        self.fail("Qt playback did not reach the expected state")

    def test_stop_then_play_reloads_selected_file(self):
        if not media_player.MULTIMEDIA_AVAILABLE:
            self.skipTest("QtMultimedia není dostupné")
        self.panel.add_media(self.paths[0])
        self.panel._btn_play.click()
        self.wait_for(lambda: self.panel._player.position() > 100)
        self.panel._btn_stop.click()
        self.assertTrue(self.panel._player.source().isEmpty())
        self.panel._btn_play.click()
        self.assertEqual(self.panel._player.source(), QUrl.fromLocalFile(self.paths[0]))
        self.wait_for(lambda: self.panel._player.position() > 100)

    def test_transport_symbols_fit_in_inherited_stylesheet(self):
        self.panel.add_media(self.paths[0])
        for button in (
            self.panel._btn_prev,
            self.panel._btn_play,
            self.panel._btn_stop,
            self.panel._btn_next,
            self.panel._btn_folder,
            self.panel._btn_clear,
            self.panel._btn_mute,
        ):
            option = QStyleOptionButton()
            option.initFrom(button)
            contents = button.style().subElementRect(
                QStyle.SubElement.SE_PushButtonContents, option, button
            )
            self.assertGreaterEqual(contents.width(), 16, button.toolTip())
            self.assertGreaterEqual(contents.height(), 16, button.toolTip())

    def test_previous_next_buttons_follow_current_selection(self):
        for path in self.paths:
            self.panel.add_media(path, select=False)
        self.assertTrue(self.panel._btn_next.isEnabled())
        self.panel._btn_next.click()
        self.assertEqual(self.panel._index, 1)
        self.assertTrue(self.panel._btn_prev.isEnabled())
        self.assertFalse(self.panel._btn_next.isEnabled())
        self.panel._btn_prev.click()
        self.assertEqual(self.panel._index, 0)

    def test_media_icons_have_contrast_on_dark_background(self):
        for button in (
            self.panel._btn_prev,
            self.panel._btn_play,
            self.panel._btn_stop,
            self.panel._btn_next,
            self.panel._btn_fullscreen,
            self.panel._btn_folder,
            self.panel._btn_clear,
            self.panel._btn_mute,
        ):
            image = button.icon().pixmap(16, 16).toImage()
            visible = [
                image.pixelColor(x, y)
                for x in range(image.width())
                for y in range(image.height())
                if image.pixelColor(x, y).alpha() > 180
            ]
            transparent = (image.width() * image.height()) - len(visible)
            self.assertTrue(visible, button.toolTip())
            # Ikona nesmí být plný obarvený čtverec (musí mít tvar / průhledné okolí)
            self.assertGreater(transparent, 30, f"Ikona je plný blok: {button.toolTip()}")
            self.assertGreater(sum(c.lightness() for c in visible) / len(visible), 150, button.toolTip())

    def test_tooltip_stylesheet_is_explicit_and_readable(self):
        css = themes.build_tooltip_stylesheet()
        self.assertIn("QToolTip", css)
        self.assertIn("background-color:", css)
        self.assertIn("color: #f8fafc", css)

    def test_fullscreen_survives_transient_x11_false_signal(self):
        if not media_player.MULTIMEDIA_AVAILABLE:
            self.skipTest("QtMultimedia není dostupné")
        self.panel._show_video(True)
        video = self.panel._video
        video.setFullScreen(True)
        # Simulace falešného signálu X11/Marco WM hned po mapování okna
        video._fullscreen_changed(False)
        QTest.qWait(150)
        self.assertTrue(video.isFullScreen())
        self.assertIsNotNone(video._embedded_parent)
        video.setFullScreen(False)
        QTest.qWait(80)
        self.assertFalse(video.isFullScreen())
        self.assertIsNone(video._embedded_parent)

    def test_audio_controls_pause_seek_and_clear(self):
        if not media_player.MULTIMEDIA_AVAILABLE:
            self.skipTest("QtMultimedia není dostupné")
        self.panel.add_media(self.paths[0])
        self.panel.set_volume(23)
        self.assertAlmostEqual(self.panel._audio.volume(), 0.23, places=2)
        self.panel.set_speed("1.5x")
        self.assertEqual(self.panel._player.playbackRate(), 1.5)
        self.panel._btn_play.click()
        self.wait_for(lambda: self.panel._player.position() > 100)
        self.panel._btn_play.click()
        self.assertEqual(self.panel._player.playbackState(), media_player.QMediaPlayer.PlaybackState.PausedState)
        self.panel._seek.setValue(1500)
        self.panel._on_seek_release()
        self.assertEqual(self.panel._player.position(), 1500)
        QTest.qWait(150)
        self.panel._btn_clear.click()
        self.assertEqual(self.panel._items, [])
        self.assertFalse(self.panel._btn_play.isEnabled())

    def test_no_multimedia_play_uses_system_fallback(self):
        with patch.object(media_player, "MULTIMEDIA_AVAILABLE", False):
            panel = media_player.MediaPlayerPanel(QLabel("Poster"))
            try:
                panel.add_media(self.paths[0])
                self.assertTrue(panel._btn_play.isEnabled())
                with patch.object(panel, "open_external") as opened:
                    panel._btn_play.click()
                    opened.assert_called_once()
                self.assertFalse(panel._speed.isEnabled())
            finally:
                panel.close()

    def test_fullscreen_round_trips_preserve_embedded_video_and_source(self):
        if not media_player.MULTIMEDIA_AVAILABLE:
            self.skipTest("QtMultimedia není dostupné")
        self.panel.add_media(self.paths[0])
        self.panel.play()
        self.wait_for(lambda: self.panel._player.position() > 100)
        self.panel._player.pause()
        position = self.panel._player.position()
        self.panel._show_video(True)
        video = self.panel._video
        source = self.panel._player.source()
        for _ in range(2):
            video.setFullScreen(True)
            QTest.qWait(80)
            self.assertTrue(video.isFullScreen())
            video.setFullScreen(False)
            QTest.qWait(80)
            self.assertFalse(video.isWindow())
            self.assertIs(video.parentWidget(), self.panel._stack)
            self.assertIs(self.panel._stack.currentWidget(), video)
            self.assertTrue(video.isVisible())
            self.assertEqual(self.panel._player.source(), source)
            self.assertEqual(self.panel._player.position(), position)

    def test_browse_button_uses_current_output_folder_and_cancel_keeps_queue(self):
        folder = [str(Path(self.paths[0]).parent)]
        self.panel._media_directory_provider = lambda: folder[0]
        with patch.object(media_player, "MediaBrowserDialog") as browser:
            dialog = browser.return_value
            dialog.exec.return_value = QDialog.DialogCode.Accepted
            dialog.selected_files = [self.paths[0]]
            dialog.autoplay = False
            self.panel._btn_browse.click()
            browser.assert_called_once_with(folder[0], self.panel)
            self.assertEqual(len(self.panel._items), 1)
            dialog.exec.return_value = QDialog.DialogCode.Rejected
            self.panel._btn_browse.click()
            self.assertEqual(len(self.panel._items), 1)


class MediaBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.nested = self.root / "Album"
        self.nested.mkdir()
        (self.root / ".thumbs").mkdir()
        for name in ("Song.MP3", "clip.mp4", "notes.txt", "unfinished.mp4.part"):
            (self.root / name).write_bytes(b"fixture")
        (self.nested / "audio.mp3").write_bytes(b"fixture")
        self.dialog = media_player.MediaBrowserDialog(str(self.root))
        self.dialog.show()
        self.wait_for(lambda: len(self.names()) == 3)

    def tearDown(self):
        self.dialog.close()
        self.dialog.deleteLater()
        self.app.processEvents()
        self.tmp.cleanup()

    def names(self):
        parent = self.dialog._view.rootIndex()
        return [
            self.dialog._proxy.index(i, 0, parent).data()
            for i in range(self.dialog._proxy.rowCount(parent))
        ]

    def wait_for(self, predicate):
        for _ in range(100):
            if predicate():
                return
            QTest.qWait(20)
        self.fail("Filesystem browser did not load the expected rows")

    def index_named(self, name):
        parent = self.dialog._view.rootIndex()
        for i in range(self.dialog._proxy.rowCount(parent)):
            index = self.dialog._proxy.index(i, 0, parent)
            if index.data() == name:
                return index
        self.fail(f"Missing browser row: {name}")

    def test_filters_media_without_hiding_directories(self):
        self.assertEqual(set(self.names()), {"Album", "Song.MP3", "clip.mp4"})
        self.dialog._search.setText("song")
        self.wait_for(lambda: set(self.names()) == {"Album", "Song.MP3"})
        self.dialog._search.clear()
        self.dialog._kind.setCurrentIndex(1)
        self.wait_for(lambda: set(self.names()) == {"Album", "clip.mp4"})
        self.dialog._kind.setCurrentIndex(2)
        self.wait_for(lambda: set(self.names()) == {"Album", "Song.MP3"})

    def test_multiple_selection_adds_to_queue_and_missing_files_are_skipped(self):
        selection = self.dialog._view.selectionModel()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        for name in ("Song.MP3", "clip.mp4"):
            selection.select(self.index_named(name), flags)
        (self.root / "clip.mp4").unlink()
        self.dialog._add.click()
        self.assertEqual([Path(p) for p in self.dialog.selected_files], [self.root / "Song.MP3"])
        self.assertFalse(self.dialog.autoplay)


class DownloadEngineTests(unittest.TestCase):
    def test_download_only_does_not_import_whisper(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder) / "audio.mp3"
            audio.write_bytes(b"fixture")
            worker = downloader.TranscribeWorker(
                ["YT:https://youtube.com/watch?v=test"],
                {
                    "yt_download_video": False,
                    "yt_download_audio": True,
                    "export_txt": False,
                    "export_srt": False,
                    "export_vtt": False,
                    "export_json": False,
                },
                folder,
            )
            finished, logs = [], []
            worker.finished_signal.connect(lambda count, duration: finished.append(count))
            worker.log_signal.connect(logs.append)
            with patch.dict(sys.modules, {"whisper": None, "torch": None}), patch.object(
                worker,
                "download_video_url",
                return_value={"audio_path": str(audio), "audio_files": [str(audio)]},
            ):
                worker.run()
            self.assertEqual(finished, [1], logs)

    def test_audio_only_batch_api_reports_saved_files(self):
        with tempfile.TemporaryDirectory() as folder:
            def downloaded(worker, url, **kwargs):
                p = Path(folder) / (url.rsplit("=", 1)[-1] + ".mp3")
                p.write_bytes(b"fixture")
                return {"folder": folder, "audio_path": str(p), "audio_files": [str(p)], "downloaded_files": []}

            with patch.object(downloader.TranscribeWorker, "download_video_url", downloaded):
                result = downloader.download_media(
                    "https://youtube.com/watch?v=first https://youtube.com/watch?v=second",
                    output_dir=folder,
                    download_video=False,
                    download_audio=True,
                )
            self.assertTrue(result["success"], result)
            self.assertEqual(result["count"], 2)
            self.assertEqual(len(result["audio_files"]), 2)
            self.assertEqual(result["video_files"], [])

    def test_playlist_keeps_all_audio_and_offers_all_tracks(self):
        import yt_dlp

        class LocalYDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, url, download=True, **kwargs):
                for i in (1, 2):
                    path = (
                        self.opts["outtmpl"]
                        .replace("%(title)s", f"Track{i}")
                        .replace("%(id)s", str(i))
                        .replace("%(ext)s", "m4a")
                    )
                    Path(path).write_bytes(b"fixture")
                return {"title": "Playlist", "_type": "playlist", "entries": [{"id": "1"}, {"id": "2"}]}

        with tempfile.TemporaryDirectory() as folder:
            worker = downloader.TranscribeWorker([], {"yt_download_video": False, "yt_download_audio": True}, folder)
            media = []
            worker.media_signal.connect(lambda path, title: media.append(path))

            def converted(src, out, from_video, **kwargs):
                dest = Path(out) / (kwargs.get("name", "audio") + ".mp3")
                dest.write_bytes(Path(src).read_bytes())
                return str(dest)

            with patch.object(yt_dlp, "YoutubeDL", LocalYDL), patch.object(worker, "_mp3_from", converted):
                result = worker.download_video_url("https://vimeo.com/playlist/test", max_videos=2)
            self.assertEqual(len(result.get("audio_files", [])), 2)
            self.assertEqual(len(set(media)), 2)
            self.assertTrue(all(Path(p).is_file() for p in media))

    def test_mute_video_does_not_redownload_audio_from_network(self):
        import yt_dlp

        calls = []

        class MuteVideoYDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, url, download=True, **kwargs):
                if not download:
                    return {"title": "SilentClip", "id": "abc", "is_live": False}
                calls.append(self.opts.get("outtmpl", ""))
                path = self.opts["outtmpl"].replace("%(ext)s", "mp4")
                Path(path).write_bytes(b"mute-video-fixture")
                return {"title": "SilentClip", "id": "abc"}

        with tempfile.TemporaryDirectory() as folder:
            worker = downloader.TranscribeWorker([], {"yt_download_video": True, "yt_download_audio": True}, folder)
            with patch.object(yt_dlp, "YoutubeDL", MuteVideoYDL), patch.object(worker, "_mp3_from", return_value=None):
                result = worker.download_video_url("https://vimeo.com/123456")
            # Video bylo staženo jednou, ale po zjištění že nemá zvukovou stopu nesmí proběhnout 2. síťové stažení audia
            self.assertEqual(len(calls), 1, calls)
            self.assertTrue(result.get("video_path"))
            self.assertIsNone(result.get("audio_path"))

    def test_playlist_transcription_processes_all_tracks(self):
        with tempfile.TemporaryDirectory() as folder:
            t1 = Path(folder) / "Track1.mp3"
            t2 = Path(folder) / "Track2.mp3"
            t1.write_bytes(b"a1")
            t2.write_bytes(b"a2")

            transcribed = []

            class FakeModel:
                def transcribe(self, path, **kwargs):
                    transcribed.append(Path(path).name)
                    return {"text": f"text {Path(path).stem}", "language": "cs", "segments": []}

            class FakeWhisper:
                @staticmethod
                def load_model(*args, **kwargs):
                    return FakeModel()

            class FakeCuda:
                @staticmethod
                def is_available():
                    return False

            class FakeTorch:
                cuda = FakeCuda()

            worker = downloader.TranscribeWorker(
                ["YT:https://vimeo.com/playlist/test"],
                {
                    "yt_download_video": False,
                    "yt_download_audio": True,
                    "export_txt": True,
                    "export_srt": False,
                    "export_vtt": False,
                    "export_json": False,
                },
                folder,
            )
            finished = []
            worker.finished_signal.connect(lambda count, dur: finished.append(count))
            with patch.dict(sys.modules, {"whisper": FakeWhisper, "torch": FakeTorch}), patch.object(
                worker,
                "download_video_url",
                return_value={"folder": folder, "audio_path": str(t1), "audio_files": [str(t1), str(t2)]},
            ), patch.object(downloader, "load_audio_hidden", side_effect=lambda cesta: cesta):
                worker.run()
            self.assertEqual(transcribed, ["Track1.mp3", "Track2.mp3"])
            self.assertEqual(finished, [2])
            self.assertTrue((Path(folder) / "Track1.txt").is_file())
            self.assertTrue((Path(folder) / "Track2.txt").is_file())

    def test_cookie_error_triggers_fallback_without_cookies(self):
        import yt_dlp

        seen_cookies = []

        class CookieFailOnceYDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, url, download=True, **kwargs):
                seen_cookies.append("cookiesfrombrowser" in self.opts)
                if "cookiesfrombrowser" in self.opts:
                    raise RuntimeError("Could not copy Chrome cookie database")
                return {"title": "OK"}

        with tempfile.TemporaryDirectory() as folder:
            worker = downloader.TranscribeWorker([], {}, folder)
            with patch.object(yt_dlp, "YoutubeDL", CookieFailOnceYDL):
                info = worker._ydl_download_with_clients(
                    "https://vimeo.com/123",
                    {"cookiesfrombrowser": ("chrome",)},
                    is_youtube=False,
                    label="video",
                )
            self.assertEqual(info, {"title": "OK"})
            self.assertEqual(seen_cookies, [True, False])

    def test_worker_remove_item_and_set_url_formats_are_thread_safe(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = downloader.TranscribeWorker(["YT:https://a", "YT:https://b"], {}, folder)
            self.assertTrue(worker.remove_item("YT:https://b"))
            self.assertFalse(worker.remove_item("YT:https://missing"))
            self.assertEqual(worker.queue, ["YT:https://a"])
            worker.set_url_formats({"https://a": "bestvideo[height<=1080]+bestaudio"})
            self.assertEqual(worker._get_url_format("https://a", "best"), "bestvideo[height<=1080]+bestaudio")


class RecentGalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_clear_history_hides_tiles_without_deleting_files_from_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vid_dir = root / "Saved_Video"
            vid_dir.mkdir()
            vid = vid_dir / "video.mp4"
            aud = vid_dir / "audio.mp3"
            vid.write_bytes(b"video-data")
            aud.write_bytes(b"audio-data")

            gallery = media_player.RecentGallery()
            try:
                cleared_player = []
                cleared_ts = []
                gallery.clear_player_requested.connect(lambda: cleared_player.append(True))
                gallery.history_cleared.connect(cleared_ts.append)
                gallery.set_folder(root)
                self.assertEqual(len(gallery._tiles), 1)

                # Vyčištění historie nesmí smazat soubory z disku!
                gallery.clear_history()
                self.assertTrue(vid.is_file(), "Video nesmí být smazáno z disku!")
                self.assertTrue(aud.is_file(), "Audio nesmí být smazáno z disku!")
                self.assertEqual(len(gallery._tiles), 0)
                self.assertEqual(cleared_player, [True])
                self.assertEqual(len(cleared_ts), 1)

                # Ani po refreshi nebo novém načtení se stará historie nevrátí
                gallery.refresh()
                self.assertEqual(len(gallery._tiles), 0)

                # Ale nově stažený soubor po vyčištění se zase v historii ukáže
                new_dir = root / "Fresh_Download"
                new_dir.mkdir()
                fresh = new_dir / "audio.mp3"
                fresh.write_bytes(b"fresh-audio")
                future_ts = cleared_ts[0] + 5.0
                os.utime(fresh, (future_ts, future_ts))
                gallery.refresh()
                self.assertEqual(len(gallery._tiles), 1)
                self.assertIn(os.path.normcase(str(fresh)), gallery._tiles)
            finally:
                gallery.shutdown()
                gallery.close()
                gallery.deleteLater()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()

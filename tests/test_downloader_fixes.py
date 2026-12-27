# -*- coding: utf-8 -*-
"""Testy oprav stahovače: živé přenosy, prázdné složky a srozumitelné chyby přepisu (bez sítě)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from whisper_stahovac import downloader as dl


class TestCollectionAndLiveUrls(unittest.TestCase):
    def test_live_urls_are_single_videos(self):
        for url in (
            "https://www.youtube.com/@kanal/live",
            "https://www.youtube.com/@kanal/live?si=abc",
            "https://www.youtube.com/live/AAAAAAAAAA1",
            "https://www.youtube.com/channel/UCxxxxxxxx/live",
        ):
            self.assertFalse(dl.is_collection_url_for(url), url)

    def test_collections_are_detected(self):
        for url in (
            "https://www.youtube.com/@kanal",
            "https://www.youtube.com/@kanal/videos",
            "https://www.youtube.com/playlist?list=PLtest",
            "https://vimeo.com/channels/test",
        ):
            self.assertTrue(dl.is_collection_url_for(url), url)

    def test_single_video_is_not_collection(self):
        self.assertFalse(dl.is_collection_url_for("https://www.youtube.com/watch?v=AAAAAAAAAA1&list=PLtest"))
        self.assertFalse(dl.is_collection_url_for("https://www.youtube.com/watch?v=AAAAAAAAAA1"))
        # slovo "live" uprostřed názvu není živý přenos
        self.assertTrue(dl.is_collection_url_for("https://www.youtube.com/@livemusic"))


class TestEmptyFolderCleanup(unittest.TestCase):
    def test_removes_only_empty_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "1797702293_40e63c"
            empty.mkdir()
            full = Path(tmp) / "Video"
            full.mkdir()
            (full / "video.mp4").write_bytes(b"x")
            self.assertTrue(dl._remove_dir_if_empty(empty))
            self.assertFalse(empty.exists())
            self.assertFalse(dl._remove_dir_if_empty(full))
            self.assertTrue((full / "video.mp4").exists())
            self.assertFalse(dl._remove_dir_if_empty(Path(tmp) / "neexistuje"))


class TestFriendlyTranscribeError(unittest.TestCase):
    def test_silent_video(self):
        err = RuntimeError("Failed to load audio: ffmpeg version 7\n...\nOutput file does not contain any stream\n")
        msg = dl._friendly_transcribe_error("/x/nemé video.mp4", err)
        self.assertIn("nemá zvukovou stopu", msg)
        self.assertIn("nemé video.mp4", msg)
        self.assertNotIn("ffmpeg version", msg)

    def test_other_error_is_short(self):
        err = RuntimeError("první řádek chyby\n" + "dlouhý výpis\n" * 200)
        msg = dl._friendly_transcribe_error("a.wav", err)
        self.assertIn("první řádek chyby", msg)
        self.assertLess(len(msg), 300)


class TestLoadAudioHidden(unittest.TestCase):
    def test_reads_audio_without_console_window(self):
        import tempfile
        import wave
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "zvuk s háčky.wav"
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(16000)
                w.writeframes(b"\x00\x40" * 16000)
            real_run = dl.subprocess.run
            seen = {}

            def spy(cmd, **kwargs):
                seen.update(kwargs)
                kwargs.pop("hidden", None)
                return real_run(cmd, **kwargs)

            with patch.dict(dl.SUBPROCESS_FLAGS, {"hidden": True}), patch.object(dl.subprocess, "run", side_effect=spy):
                audio = dl.load_audio_hidden(str(path))
            self.assertTrue(seen.get("hidden"), "chybí příznak, který na Windows skryje černé okno")
            self.assertEqual(len(audio), 16000)
            self.assertAlmostEqual(float(audio[500]), 0.5, places=2)
            with self.assertRaises(RuntimeError):
                dl.load_audio_hidden(str(Path(folder) / "neni.wav"))


if __name__ == "__main__":
    unittest.main()

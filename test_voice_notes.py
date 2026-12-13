"""Run with: python -m unittest"""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import voice_notes as vn

NOW = datetime(2026, 12, 13, 9, 5)


class CleanText(unittest.TestCase):
    def test_removes_whatsapp_names_and_times(self):
        pasted = ("[12:03, 13/12/2026] Ouma Sarie: Goeie more!\n"
                  "[12:04, 13/12/2026] +27 82 555 0100: Ons eet om 18:30: kom asseblief.\n"
                  "[13/12/2026, 9:05:11 am] Oom Piet: Dankie")
        self.assertEqual(vn.clean_text(pasted),
                         "Goeie more!\nOns eet om 18:30: kom asseblief.\nDankie")

    def test_leaves_ordinary_text_alone(self):
        for text in ("Onthou: die trein kom 12:03 aan.", "Sien [bladsy 4] vir meer: lees dit.",
                     "'n Tak val op 'n lyn.", "2 * 3 * 4", "my_file_name", "Môre, Noorweë, België"):
            self.assertEqual(vn.clean_text(text), text)

    def test_removes_marks_and_emoji(self):
        self.assertEqual(vn.clean_text("*Baie* _geluk_ ~oud~ \U0001F382❤️"),
                         "Baie geluk oud")


class Files(unittest.TestCase):
    def test_name_uses_first_words_and_never_replaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            first = vn.output_path("Hoe gaan dit? Ek's reg/links: nou", NOW, folder)
            self.assertEqual(first.name, "Hoe gaan dit Ek's reg (13 Dec 09.05).mp3")
            first.touch()
            second = vn.output_path("Hoe gaan dit? Ek's reg/links: nou", NOW, folder)
            self.assertEqual(second.name, "Hoe gaan dit Ek's reg (13 Dec 09.05) 2.mp3")

    def test_length(self):
        self.assertEqual(vn.length_label(307008), "0:51")
        self.assertEqual(vn.length_label(540144), "1:30")

    def test_failed_speech_leaves_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.mp3"

            def broken(_self, name):
                Path(name).write_bytes(b"half")
                raise ConnectionError("offline")
            with mock.patch.object(vn.edge_tts.Communicate, "save_sync", broken):
                with self.assertRaises(ConnectionError):
                    vn.make_mp3("Hallo", "af-ZA-WillemNeural", "+0%", path)
            self.assertEqual(list(Path(tmp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()

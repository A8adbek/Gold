from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from uuid import uuid4

from PIL import Image
from pypdf import PdfReader
from pypdf.generic import ContentStream

from agent import render_preview
from drive_queue import Queue
from layout import make_pdf, MM
from queue_core import check_pdf, make_command, open_db, process, read_command


FOLDER = "test-queue-folder"


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "jobs.sqlite3"
        stream = BytesIO()
        make_pdf(stream)
        self.pdf = stream.getvalue()
        self.uid = uuid4()
        self.job = make_command(self.pdf, "source12345", self.uid)
        self.name = f"PRINT-{self.uid}.json"

    def test_dimensions(self):
        reader = PdfReader(BytesIO(self.pdf))
        page = reader.pages[0]
        for actual, expected in zip(page.mediabox, (0, 0, 210, 297)):
            self.assertAlmostEqual(float(actual) / MM, expected, places=3)
        boxes = [list(map(float, args)) for args, op in ContentStream(page.get_contents(), reader).operations
                 if op == b"re"]
        self.assertEqual(len(boxes), 3)
        for y, box in zip((197.5, 103.5, 9.5), boxes):
            for actual, expected in zip(box, (17.5, y, 175, 90)):
                self.assertAlmostEqual(actual / MM, expected, places=3)

    def test_single_design_slots(self):
        path = Path(self.temp.name) / "design.png"
        Image.new("RGB", (32, 16)).save(path)
        for slot, y in enumerate((197.5, 103.5, 9.5), 1):
            stream = BytesIO()
            make_pdf(stream, [path], "stretch", slot)
            pdf = PdfReader(BytesIO(stream.getvalue()))
            boxes = [args for args, op in ContentStream(pdf.pages[0].get_contents(), pdf).operations
                     if op == b"re"]
            self.assertEqual(len(boxes), 1)
            self.assertAlmostEqual(float(boxes[0][1]) / MM, y, places=3)

    def test_preview(self):
        self.assertEqual(render_preview(self.pdf).size, (370, 522))

    def test_source_pixels(self):
        images = []
        for index, (w, h) in enumerate(((1780, 890), (1770, 900), (1790, 880))):
            path = Path(self.temp.name) / f"design{index}.png"
            Image.new("RGB", (w, h), (10 * index, 30, 100)).save(path)
            images.append(path)
        for mode in ("contain", "stretch"):
            stream = BytesIO()
            make_pdf(stream, images, mode)
            page = PdfReader(BytesIO(stream.getvalue())).pages[0]
            self.assertCountEqual([item.image.size for item in page.images],
                                  [(1780, 890), (1770, 900), (1790, 880)])

    def test_command_and_tampering(self):
        self.assertEqual(read_command(json.dumps(self.job), self.name), self.job)
        for values in ({"approved": False}, {"copies": True}, {"action": "anything"},
                       {"created_at": "2020-01-01T00:00:00+00:00"}):
            with self.assertRaises(ValueError):
                read_command(json.dumps(self.job | values), self.name)
        with self.assertRaises(ValueError):
            check_pdf(self.pdf[:-1], self.job)
        with self.assertRaises(ValueError):
            bad = b"%PDF-".ljust(42) + b"%%EO\x00"
            check_pdf(bad, make_command(bad, "source12345", self.uid))

    def test_dry_run_pause_and_restart(self):
        submit = Mock()
        db = open_db(self.path)
        self.assertEqual(process(db, self.job, "command1", self.pdf, False, submit), "NAVBATDA")
        dry = self.job | {"job_id": str(uuid4()), "action": "dry-run"}
        self.assertEqual(process(db, dry, "dry", self.pdf, True, submit), "SINOV_TAYYOR")
        submit.assert_not_called()
        self.assertEqual(process(db, self.job, "command1", self.pdf, True, submit), "WINDOWS_QABUL_QILDI")
        db.close()
        db = open_db(self.path)
        process(db, self.job, "command2", self.pdf, True, submit)
        process(db, self.job | {"job_id": str(uuid4())}, "command1", self.pdf, True, submit)
        submit.assert_called_once_with(self.pdf, 1)
        db.close()

    def test_ambiguous_spooler_result_is_not_retried(self):
        db = open_db(self.path)
        submit = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            process(db, self.job, "command1", self.pdf, True, submit)
        db.close()
        db = open_db(self.path)
        self.assertEqual(process(db, self.job, "command1", self.pdf, True, submit), "TEKSHIRISH_KERAK")
        submit.assert_called_once()
        db.close()

    def test_drive_json_and_pdf_must_be_in_queue(self):
        db = open_db(self.path)
        queue = Queue(None, FOLDER)
        command = {"name": self.name, "id": "cmd", "mimeType": "application/json"}
        pdf = {"mimeType": "application/pdf", "parents": [FOLDER], "id": "source12345"}
        queue.metadata = Mock(side_effect=[
            {"mimeType": "application/vnd.google-apps.folder"},
            {"files": [{"name": "PRINT-plain.pdf", "mimeType": "application/pdf"}, command]},
            pdf | {"parents": ["other-folder"]},
        ])
        queue.download = Mock(return_value=json.dumps(self.job).encode())
        submit, report = Mock(), Mock()
        queue.scan(db, True, submit, report)
        submit.assert_not_called()
        self.assertEqual(queue.download.call_count, 1)
        self.assertTrue(report.call_args.args[1].startswith("XATO"))
        db.close()

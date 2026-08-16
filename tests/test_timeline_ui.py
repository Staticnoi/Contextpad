from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication, QHeaderView

from context_dialogs import ProjectDashboardDialog
from storage import NoteStore


class TimelineUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = NoteStore(Path(self.temp_dir.name) / "notes.json")
        self.store.create_project_context("Workout Plan")
        project = self.store.get_note("project", "Workout Plan")
        project["sessions"] = [
            {
                "id": "session-1786692168651509500",
                "started_at": "2026-08-14 14:22:48",
                "ended_at": "2026-08-14 14:41:08",
                "duration_seconds": 1100,
            }
        ]
        project["active_session"] = None
        self.store.data["timeline"] = [
            {
                "timestamp": "2026-08-14 14:22:48",
                "event": "context_started",
                "type": "project",
                "name": "Workout Plan",
                "detail": "",
                "session_id": "session-1786692168651509500",
            },
            {
                "timestamp": "2026-08-14 14:41:08",
                "event": "session_ended",
                "type": "project",
                "name": "Workout Plan",
                "detail": "18m 20s",
                "session_id": "session-1786692168651509500",
            },
        ]
        self.store.save()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_timeline_uses_aligned_columns_and_human_session_label(self) -> None:
        dialog = ProjectDashboardDialog(self.store, "Workout Plan", "Timeline")
        self.addCleanup(dialog.close)

        tree = dialog.timeline_tree
        date_row = tree.topLevelItem(0)
        session_row = date_row.child(0)

        self.assertFalse(tree.rootIsDecorated())
        self.assertEqual(tree.indentation(), 0)
        self.assertTrue(tree.uniformRowHeights())
        for column in range(3):
            self.assertEqual(
                tree.header().sectionResizeMode(column),
                QHeaderView.ResizeMode.Stretch,
            )

        self.assertEqual(date_row.text(0), "2026-08-14")
        self.assertEqual(session_row.text(0), "14:22–14:41")
        self.assertEqual(session_row.text(1), "Session 1")
        self.assertEqual(session_row.text(2), "18m 20s")
        self.assertNotIn("1786692168651509500", session_row.text(1))
        self.assertEqual(session_row.child(0).text(0), "14:41:08")
        self.assertEqual(session_row.child(1).text(0), "14:22:48")


if __name__ == "__main__":
    unittest.main()

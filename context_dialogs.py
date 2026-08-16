from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from local_search import ContextSearchResult, ProjectSearchService
from storage import NoteStore


class ProjectContextDialog(QDialog):
    def __init__(
        self,
        observation: dict[str, Any] | None = None,
        project_name: str = "",
        project: dict[str, Any] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit Project Context" if project else "New Project Context")
        self.setMinimumSize(620, 610)
        observation = observation or {}
        project = project or {}

        layout = QVBoxLayout(self)
        title = QLabel("Project Context")
        title.setObjectName("noteTitle")
        layout.addWidget(title)
        hint = QLabel("Associations are manual. Detection priority: window title → executable → folder/path.")
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        form = QFormLayout()
        self.name_input = QLineEdit(project_name)
        self.name_input.setPlaceholderText("Project name")
        form.addRow("Name", self.name_input)

        self.description_input = QTextEdit()
        self.description_input.setFixedHeight(84)
        self.description_input.setPlainText(str(project.get("description", "")))
        self.description_input.setPlaceholderText("What is this project/context for?")
        form.addRow("Description", self.description_input)

        detected_application = str(observation.get("application", ""))
        detected_executable = str(observation.get("executable", ""))
        detected_title = str(observation.get("title", ""))
        self.applications_input = QTextEdit()
        self.applications_input.setFixedHeight(58)
        self.applications_input.setPlainText("\n".join(project.get("linked_applications", []) or ([detected_application] if detected_application and detected_application != "Unknown App" else [])))
        form.addRow("Applications", self.applications_input)

        self.executables_input = QTextEdit()
        self.executables_input.setFixedHeight(58)
        self.executables_input.setPlainText("\n".join(project.get("linked_executables", []) or ([detected_executable] if detected_executable else [])))
        form.addRow("Executables", self.executables_input)

        self.title_patterns_input = QTextEdit()
        self.title_patterns_input.setFixedHeight(58)
        self.title_patterns_input.setPlainText("\n".join(project.get("window_title_patterns", [])))
        if detected_title:
            self.title_patterns_input.setPlaceholderText(f"Current title: {detected_title}")
        form.addRow("Title patterns", self.title_patterns_input)

        folder_row = QHBoxLayout()
        self.folders_input = QTextEdit()
        self.folders_input.setFixedHeight(72)
        self.folders_input.setPlainText("\n".join(project.get("linked_folders", [])))
        folder_row.addWidget(self.folders_input, 1)
        browse = QPushButton("Add Folder")
        browse.clicked.connect(self._add_folder)
        folder_row.addWidget(browse)
        form.addRow("Folders", folder_row)
        self.restore_check = QCheckBox("Show restore checklist when this context becomes active")
        self.restore_check.setChecked(bool(project.get("restore_settings", {}).get("show_on_activate", False)))
        form.addRow("Workspace Restore", self.restore_check)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(self._validate)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Link Project Folder")
        if not folder:
            return
        existing = self._lines(self.folders_input.toPlainText())
        if folder not in existing:
            existing.append(folder)
        self.folders_input.setPlainText("\n".join(existing))

    def _validate(self) -> None:
        if not self.name_input.text().strip():
            QMessageBox.warning(self, "ContextPad", "Project name cannot be empty.")
            return
        self.accept()

    def values(self) -> dict[str, Any]:
        return {
            "name": self.name_input.text().strip(),
            "description": self.description_input.toPlainText().strip(),
            "linked_applications": self._lines(self.applications_input.toPlainText()),
            "linked_executables": self._lines(self.executables_input.toPlainText()),
            "window_title_patterns": self._lines(self.title_patterns_input.toPlainText()),
            "linked_folders": self._lines(self.folders_input.toPlainText()),
            "restore_settings": {"show_on_activate": self.restore_check.isChecked()},
        }

    @staticmethod
    def _lines(text: str) -> list[str]:
        values: list[str] = []
        for line in str(text).replace(",", "\n").splitlines():
            value = line.strip()
            if value and value not in values:
                values.append(value)
        return values


class SearchDialog(QDialog):
    note_requested = Signal(str, str)

    SCOPES = {
        "Current Context": "current_context",
        "All Contexts": "all_contexts",
        "Current Notes": "current_notes",
        "Current Files": "current_files",
        "Custom Folder": "custom_folder",
    }
    MODES = {
        "Case Insensitive": "case_insensitive",
        "Case Sensitive": "case_sensitive",
        "Regex": "regex",
        "Substring": "substring",
    }
    TARGETS = {"Name + Content": "both", "Name Only": "name", "Content Only": "content"}

    def __init__(self, store: NoteStore, current_context: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.current_context = current_context
        self.service = ProjectSearchService(store)
        self.results: list[ContextSearchResult] = []
        self.setWindowTitle("Local Search")
        self.setMinimumSize(1020, 680)

        layout = QVBoxLayout(self)
        title = QLabel("Local Search")
        title.setObjectName("noteTitle")
        layout.addWidget(title)
        hint = QLabel("Search anything you want here")
        hint.setObjectName("mutedLabel")
        layout.addWidget(hint)

        controls = QHBoxLayout()
        self.query_input = QLineEdit()
        self.query_input.setPlaceholderText("Search notes, tasks, captures, resources, and files…")
        self.query_input.returnPressed.connect(self._search)
        controls.addWidget(self.query_input, 1)
        self.mode_combo = QComboBox(); self.mode_combo.addItems(self.MODES)
        controls.addWidget(self.mode_combo)
        self.target_combo = QComboBox(); self.target_combo.addItems(self.TARGETS)
        controls.addWidget(self.target_combo)
        self.scope_combo = QComboBox(); self.scope_combo.addItems(self.SCOPES)
        self.scope_combo.currentTextChanged.connect(self._scope_changed)
        controls.addWidget(self.scope_combo)
        search_button = QPushButton("Search")
        search_button.clicked.connect(self._search)
        controls.addWidget(search_button)
        layout.addLayout(controls)

        custom_row = QHBoxLayout()
        self.custom_folder_input = QLineEdit()
        self.custom_folder_input.setPlaceholderText("Custom folder")
        custom_row.addWidget(self.custom_folder_input, 1)
        custom_button = QPushButton("Browse")
        custom_button.clicked.connect(self._browse_folder)
        custom_row.addWidget(custom_button)
        self.custom_folder_widget = QWidget()
        self.custom_folder_widget.setLayout(custom_row)
        self.custom_folder_widget.hide()
        layout.addWidget(self.custom_folder_widget)

        self.result_tree = QTreeWidget()
        self.result_tree.setHeaderLabels(["Type", "Title", "Context", "Location", "Snippet", "Path"])
        self.result_tree.setAlternatingRowColors(True)
        self.result_tree.itemDoubleClicked.connect(lambda *_: self._open_selected())
        layout.addWidget(self.result_tree, 1)

        action_row = QHBoxLayout()
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("mutedLabel")
        action_row.addWidget(self.status_label, 1)
        for label, callback in (
            ("Open", self._open_selected),
            ("Reveal", self._reveal_selected),
            ("Copy Path", self._copy_path),
            ("Pin", self._pin_selected),
            ("Save Reference", self._save_reference),
        ):
            button = QPushButton(label); button.clicked.connect(callback); action_row.addWidget(button)
        close = QPushButton("Close"); close.clicked.connect(self.accept); action_row.addWidget(close)
        layout.addLayout(action_row)

    def _scope_changed(self, text: str) -> None:
        self.custom_folder_widget.setVisible(self.SCOPES.get(text) == "custom_folder")

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Search Folder")
        if folder:
            self.custom_folder_input.setText(folder)

    def _search(self) -> None:
        query = self.query_input.text()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.results = self.service.search(
                query,
                mode=self.MODES[self.mode_combo.currentText()],
                target=self.TARGETS[self.target_combo.currentText()],
                scope=self.SCOPES[self.scope_combo.currentText()],
                current_context=self.current_context,
                custom_folder=self.custom_folder_input.text().strip(),
            )
        except ValueError as error:
            QMessageBox.warning(self, "Local Search", str(error))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.result_tree.clear()
        for index, result in enumerate(self.results):
            item = QTreeWidgetItem([
                result.result_type, result.title, result.context, result.location,
                result.snippet, result.path,
            ])
            item.setData(0, Qt.ItemDataRole.UserRole, index)
            self.result_tree.addTopLevelItem(item)
        for column in range(6):
            self.result_tree.resizeColumnToContents(column)
        self.status_label.setText(f"{len(self.results)} result(s)")
        if self.current_context:
            self.store.record_search(self.current_context, query, self.SCOPES[self.scope_combo.currentText()], len(self.results))

    def _selected_result(self) -> ContextSearchResult | None:
        item = self.result_tree.currentItem()
        if item is None:
            return None
        index = int(item.data(0, Qt.ItemDataRole.UserRole))
        return self.results[index] if 0 <= index < len(self.results) else None

    def _open_selected(self) -> None:
        result = self._selected_result()
        if result is None:
            return
        if result.note_type and result.note_name:
            self.note_requested.emit(result.note_type, result.note_name)
            return
        if result.path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(result.path))
            if result.context in self.store.project_contexts():
                self.store.record_recent_file(result.context, result.path, important=True)

    def _reveal_selected(self) -> None:
        result = self._selected_result()
        if result and result.path:
            path = Path(result.path)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent if path.is_file() else path)))

    def _copy_path(self) -> None:
        result = self._selected_result()
        if result:
            QApplication.clipboard().setText(result.path or result.location)

    def _target_context(self, result: ContextSearchResult) -> str:
        if result.context in self.store.project_contexts():
            return result.context
        return self.current_context

    def _pin_selected(self) -> None:
        result = self._selected_result()
        if result is None:
            return
        context = self._target_context(result)
        if not context:
            QMessageBox.warning(self, "Local Search", "Select a Project Context before pinning.")
            return
        location = result.path or result.location
        self.store.pin_project_resource(context, location, "file" if result.path else "reference", result.title)
        self.status_label.setText(f"Pinned to {context}")

    def _save_reference(self) -> None:
        result = self._selected_result()
        if result is None:
            return
        context = self._target_context(result)
        if not context:
            QMessageBox.warning(self, "Local Search", "Select a Project Context before saving a reference.")
            return
        self.store.save_snippet(context, result.snippet, result.path or result.location)
        self.status_label.setText(f"Reference saved to {context}")


class ProjectDashboardDialog(QDialog):
    context_changed = Signal()
    note_requested = Signal(str, str)
    edit_requested = Signal(str)

    EVENT_LABELS = {
        "context_created": "Context created",
        "context_started": "Context started",
        "context_resumed": "Context resumed",
        "important_file_opened": "Important file opened",
        "search_performed": "Search",
        "capture_created": "Capture created",
        "task_created": "Task created",
        "task_completed": "Task completed",
        "goal_updated": "Goal updated",
        "file_pinned": "File pinned",
        "session_resumed": "Session resumed",
        "session_ended": "Session ended",
        "workspace_resumed": "Workspace resumed",
    }

    def __init__(self, store: NoteStore, project_name: str, initial_tab: str = "Resume", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.project_name = project_name
        self._loading_tasks = False
        self.setWindowTitle(f"Project Context · {project_name}")
        self.setMinimumSize(900, 680)
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        title = QLabel(project_name); title.setObjectName("noteTitle"); header.addWidget(title)
        header.addStretch()
        edit_button = QPushButton("Edit Associations")
        edit_button.clicked.connect(self._request_edit)
        header.addWidget(edit_button)
        self.health_badge = QLabel(); self.health_badge.setObjectName("timeLabel"); header.addWidget(self.health_badge)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_resume_tab(), "Resume")
        self.tabs.addTab(self._build_tasks_tab(), "Tasks")
        self.tabs.addTab(self._build_timeline_tab(), "Timeline")
        self.tabs.addTab(self._build_restore_tab(), "Restore")
        self.tabs.addTab(self._build_health_tab(), "Health")
        layout.addWidget(self.tabs, 1)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index) == initial_tab:
                self.tabs.setCurrentIndex(index)
                break
        self.refresh()

    def _request_edit(self) -> None:
        self.accept()
        self.edit_requested.emit(self.project_name)

    def _build_resume_tab(self) -> QWidget:
        tab = QWidget(); layout = QVBoxLayout(tab)
        self.resume_report = QTextEdit(); self.resume_report.setReadOnly(True); layout.addWidget(self.resume_report, 1)
        important_row = QHBoxLayout()
        self.important_note_input = QLineEdit(); self.important_note_input.setPlaceholderText("Important note for the next session")
        save_important = QPushButton("Save Important Note"); save_important.clicked.connect(self._save_important_note)
        important_row.addWidget(self.important_note_input, 1); important_row.addWidget(save_important)
        layout.addLayout(important_row)
        actions = QHBoxLayout()
        for label, callback in (
            ("Resume", self._resume),
            ("Open Recent Files", self._open_recent_files),
            ("View Last Session", self._view_last_session),
            ("View Tasks", lambda: self.tabs.setCurrentIndex(1)),
            ("Dismiss", self._dismiss_resume),
        ):
            button = QPushButton(label); button.clicked.connect(callback); actions.addWidget(button)
        layout.addLayout(actions)
        return tab

    def _build_tasks_tab(self) -> QWidget:
        tab = QWidget(); layout = QVBoxLayout(tab)
        row = QHBoxLayout()
        self.task_input = QLineEdit(); self.task_input.setPlaceholderText("New task")
        self.priority_combo = QComboBox(); self.priority_combo.addItems(["normal", "high", "low"])
        add = QPushButton("Add Task"); add.clicked.connect(self._add_task)
        row.addWidget(self.task_input, 1); row.addWidget(self.priority_combo); row.addWidget(add)
        layout.addLayout(row)
        self.task_list = QListWidget(); self.task_list.itemChanged.connect(self._task_changed); layout.addWidget(self.task_list, 1)
        capture_row = QHBoxLayout()
        self.capture_input = QLineEdit(); self.capture_input.setPlaceholderText("Capture an observation, issue, or error")
        self.capture_kind_combo = QComboBox(); self.capture_kind_combo.addItems(["capture", "issue", "error"])
        capture_button = QPushButton("Add Capture"); capture_button.clicked.connect(self._add_capture)
        capture_row.addWidget(self.capture_input, 1); capture_row.addWidget(self.capture_kind_combo); capture_row.addWidget(capture_button)
        layout.addLayout(capture_row)
        self.capture_list = QListWidget(); self.capture_list.itemDoubleClicked.connect(lambda *_: self._toggle_capture()); layout.addWidget(self.capture_list, 1)
        resolve_capture = QPushButton("Toggle Capture Resolved"); resolve_capture.clicked.connect(self._toggle_capture); layout.addWidget(resolve_capture)
        return tab

    def _build_timeline_tab(self) -> QWidget:
        tab = QWidget(); layout = QVBoxLayout(tab)
        self.timeline_tree = QTreeWidget()
        self.timeline_tree.setObjectName("timelineTree")
        self.timeline_tree.setHeaderLabels(["When", "Event", "Detail"])
        self.timeline_tree.setRootIsDecorated(False)
        self.timeline_tree.setIndentation(0)
        self.timeline_tree.setUniformRowHeights(True)
        for column in range(3):
            self.timeline_tree.header().setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.Stretch,
            )
        layout.addWidget(self.timeline_tree, 1)
        actions = QHBoxLayout()
        for label, callback in (
            ("Open Associated File", self._timeline_open),
            ("Open Capture", self._timeline_capture),
            ("Convert to Task", self._timeline_to_task),
            ("Pin", self._timeline_pin),
            ("Resume Session", self._resume),
        ):
            button = QPushButton(label); button.clicked.connect(callback); actions.addWidget(button)
        layout.addLayout(actions)
        return tab

    def _build_restore_tab(self) -> QWidget:
        tab = QWidget(); layout = QVBoxLayout(tab)
        hint = QLabel("Choose exactly which project resources to reopen. ContextPad never restores the whole desktop.")
        hint.setWordWrap(True); hint.setObjectName("mutedLabel"); layout.addWidget(hint)
        self.restore_list = QListWidget(); layout.addWidget(self.restore_list, 1)
        resume = QPushButton("Resume Workspace"); resume.clicked.connect(self._resume_workspace); layout.addWidget(resume)
        return tab

    def _build_health_tab(self) -> QWidget:
        tab = QWidget(); layout = QVBoxLayout(tab)
        self.completed_check = QCheckBox("Mark Project Context as Completed")
        self.completed_check.toggled.connect(self._set_context_completed)
        layout.addWidget(self.completed_check)
        self.health_report = QLabel(); self.health_report.setWordWrap(True); layout.addWidget(self.health_report)
        resurfacing_title = QLabel("Smart Resurfacing (max 3)"); resurfacing_title.setObjectName("noteTitle"); layout.addWidget(resurfacing_title)
        self.resurfacing_list = QListWidget(); layout.addWidget(self.resurfacing_list, 1)
        actions = QHBoxLayout()
        for label, action in (("Keep Showing", "keep"), ("Hide", "hide"), ("Snooze", "snooze"), ("Pin", "pin"), ("Mark Complete", "complete")):
            button = QPushButton(label); button.clicked.connect(lambda _checked=False, value=action: self._resurfacing_action(value)); actions.addWidget(button)
        layout.addLayout(actions)
        return tab

    def refresh(self) -> None:
        summary = self.store.resume_context_summary(self.project_name)
        project = self.store.get_note("project", self.project_name)
        lines = [
            f"Description: {project.get('description', '') or '—'}",
            f"Last active: {summary['last_active'] or 'Never'}",
            f"Previous session: {self.store.format_duration(summary['previous_session_duration'])}",
            f"Last goal: {summary['last_goal'] or '—'}",
            "",
            "Last files:",
        ]
        if summary["last_files"]:
            lines.extend(f"• {item.get('path', '')}" for item in summary["last_files"])
        else:
            lines.append("• None")
        lines.append("\nRecent searches:")
        if summary["last_searches"]:
            lines.extend(f"• {item.get('query', '')} ({item.get('result_count', 0)} results)" for item in summary["last_searches"])
        else:
            lines.append("• None")
        lines.append("\nUnfinished tasks:")
        if summary["unfinished_tasks"]:
            lines.extend(f"• {item.get('text', '')}" for item in summary["unfinished_tasks"])
        else:
            lines.append("• None")
        if summary["important_note"]:
            lines.extend(["", "Important note:", summary["important_note"]])
        if summary["last_snippets"]:
            lines.extend(["", "Saved snippets:"])
            lines.extend(f"• {item.get('text', '')}" for item in summary["last_snippets"])
        if summary["issues"]:
            lines.extend(["", "Errors / issues:"])
            lines.extend(f"• {item.get('text', '')}" for item in summary["issues"])
        if summary["timeline"]:
            lines.extend(["", "Meaningful timeline:"])
            lines.extend(
                f"• {item.get('timestamp', '')} · {self.EVENT_LABELS.get(str(item.get('event', '')), str(item.get('event', '')))}"
                for item in summary["timeline"][-5:]
            )
        self.resume_report.setPlainText("\n".join(lines))
        self.important_note_input.setText(str(project.get("last_important_note", "")))

        self._loading_tasks = True
        self.task_list.clear()
        for task in project.get("tasks", []):
            item = QListWidgetItem(f"[{task.get('priority', 'normal')}] {task.get('text', '')}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if task.get("completed") else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, str(task.get("id", "")))
            self.task_list.addItem(item)
        self._loading_tasks = False

        self.capture_list.clear()
        for capture in project.get("captures", []):
            state = "Resolved" if capture.get("resolved") else "Open"
            item = QListWidgetItem(f"[{capture.get('kind', 'capture')}] {capture.get('text', '')} · {state}")
            item.setData(Qt.ItemDataRole.UserRole, str(capture.get("id", "")))
            self.capture_list.addItem(item)

        self.timeline_tree.clear()
        timeline_events = self.store.meaningful_timeline(self.project_name)
        session_ids: list[str] = []
        session_event_times: dict[str, list[str]] = {}
        for event in timeline_events:
            session_id = str(event.get("session_id", "")) or "outside-session"
            timestamp = str(event.get("timestamp", ""))
            session_event_times.setdefault(session_id, []).append(timestamp)
            if session_id != "outside-session" and session_id not in session_ids:
                session_ids.append(session_id)

        session_numbers = {
            session_id: index
            for index, session_id in enumerate(session_ids, start=1)
        }
        session_details: dict[str, dict[str, Any]] = {}
        for session in project.get("sessions", []):
            if isinstance(session, dict) and session.get("id"):
                session_details[str(session["id"])] = session
        active_session = project.get("active_session")
        if isinstance(active_session, dict) and active_session.get("id"):
            session_details[str(active_session["id"])] = active_session

        date_nodes: dict[str, QTreeWidgetItem] = {}
        session_nodes: dict[tuple[str, str], QTreeWidgetItem] = {}
        for event in reversed(timeline_events):
            timestamp = str(event.get("timestamp", ""))
            day = timestamp[:10] or "Unknown date"
            date_parent = date_nodes.get(day)
            if date_parent is None:
                date_parent = QTreeWidgetItem([day, self.project_name, ""])
                self._style_timeline_group(date_parent)
                date_nodes[day] = date_parent
                self.timeline_tree.addTopLevelItem(date_parent)
            session_id = str(event.get("session_id", "")) or "outside-session"
            session_key = (day, session_id)
            parent = session_nodes.get(session_key)
            if parent is None:
                session_when, session_label, session_detail = self._timeline_session_summary(
                    session_id,
                    session_numbers,
                    session_details,
                    session_event_times,
                )
                parent = QTreeWidgetItem([session_when, session_label, session_detail])
                self._style_timeline_group(parent)
                session_nodes[session_key] = parent
                date_parent.addChild(parent)
                parent.setExpanded(True)
            item = QTreeWidgetItem([
                timestamp[11:19],
                self.EVENT_LABELS.get(str(event.get("event", "")), str(event.get("event", ""))),
                str(event.get("detail", "")),
            ])
            item.setData(0, Qt.ItemDataRole.UserRole, event)
            parent.addChild(item); date_parent.setExpanded(True)

        self.restore_list.clear()
        for resource in self.store.workspace_restore_plan(self.project_name):
            item = QListWidgetItem(f"{resource['type'].title()} · {resource['label']}\n{resource['location']}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if resource.get("selected") else Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, resource)
            self.restore_list.addItem(item)

        health = self.store.context_health(self.project_name)
        self.completed_check.blockSignals(True)
        self.completed_check.setChecked(bool(project.get("completed", False)))
        self.completed_check.blockSignals(False)
        self.health_badge.setText(health["state"])
        self.health_report.setText(
            f"State: {health['state']}\n"
            f"Why: {'; '.join(health['reasons'])}\n\n"
            f"Unfinished: {health['unfinished_count']} · Oldest task: {health['oldest_task_age']}d · "
            f"Inactive: {health['days_inactive']}d · Unresolved: {health['unresolved_count']} · "
            f"Goal age: {health['goal_age']}d · Recent completions: {health['recent_completions']}"
        )
        self.resurfacing_list.clear()
        for candidate in self.store.resurfacing_items(self.project_name):
            item = QListWidgetItem(f"{candidate['title']}\nScore {candidate['score']}: {', '.join(candidate['reasons'])}")
            item.setData(Qt.ItemDataRole.UserRole, candidate)
            self.resurfacing_list.addItem(item)

    @staticmethod
    def _style_timeline_group(item: QTreeWidgetItem) -> None:
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        for column in range(3):
            font = item.font(column)
            font.setBold(True)
            item.setFont(column, font)

    def _timeline_session_summary(
        self,
        session_id: str,
        session_numbers: dict[str, int],
        session_details: dict[str, dict[str, Any]],
        session_event_times: dict[str, list[str]],
    ) -> tuple[str, str, str]:
        event_times = [
            timestamp
            for timestamp in session_event_times.get(session_id, [])
            if len(timestamp) >= 16
        ]
        fallback_start = min(event_times) if event_times else ""
        fallback_end = max(event_times) if event_times else ""

        if session_id == "outside-session":
            return (
                self._timeline_time_range(fallback_start, fallback_end),
                "Activity outside a session",
                "",
            )

        details = session_details.get(session_id, {})
        started_at = str(details.get("started_at", "")) or fallback_start
        ended_at = str(details.get("ended_at", ""))
        is_active = bool(details) and not ended_at
        range_end = ended_at or ("Now" if is_active else fallback_end)
        duration = "Active now" if is_active else self.store.format_duration(
            int(details.get("duration_seconds", 0) or 0)
        )
        if not details:
            duration = "Recorded activity"
        return (
            self._timeline_time_range(started_at, range_end),
            f"Session {session_numbers.get(session_id, 1)}",
            duration,
        )

    @staticmethod
    def _timeline_time_range(started_at: str, ended_at: str) -> str:
        def clock(value: str) -> str:
            if value == "Now":
                return value
            return value[11:16] if len(value) >= 16 else value

        start = clock(started_at)
        end = clock(ended_at)
        if start and end and start != end:
            return f"{start}–{end}"
        return start or end or "—"

    def _resume(self) -> None:
        self.store.start_context_session(self.project_name, resumed=True)
        self.store.resume_recovery("project", self.project_name) if self.store.has_recoverable_session("project", self.project_name) else None
        self.context_changed.emit(); self.refresh()

    def _dismiss_resume(self) -> None:
        dismissed = self.store.settings().setdefault("dismissed_resume_contexts", {})
        dismissed[self.project_name] = self.store.resume_context_summary(self.project_name).get("previous_session_id", "")
        self.store.save(); self.context_changed.emit()

    def _save_important_note(self) -> None:
        self.store.set_important_note(self.project_name, self.important_note_input.text())
        self.context_changed.emit(); self.refresh()

    def _open_recent_files(self) -> None:
        for item in self.store.resume_context_summary(self.project_name)["last_files"]:
            path = str(item.get("path", ""))
            if path and Path(path).exists():
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
                self.store.record_recent_file(self.project_name, path, important=True)

    def _view_last_session(self) -> None:
        project = self.store.get_note("project", self.project_name)
        sessions = project.get("sessions", [])
        if not sessions:
            QMessageBox.information(self, "Last Session", "No completed session has been recorded yet.")
            return
        session = sessions[-1]
        QMessageBox.information(
            self,
            "Last Session",
            f"Started: {session.get('started_at', '')}\nEnded: {session.get('ended_at', '')}\n"
            f"Duration: {self.store.format_duration(int(session.get('duration_seconds', 0) or 0))}\n"
            f"Goal: {session.get('goal', '') or '—'}",
        )

    def _add_task(self) -> None:
        try:
            self.store.add_project_task(self.project_name, self.task_input.text(), self.priority_combo.currentText())
        except ValueError as error:
            QMessageBox.warning(self, "Tasks", str(error)); return
        self.task_input.clear(); self.context_changed.emit(); self.refresh()

    def _task_changed(self, item: QListWidgetItem) -> None:
        if self._loading_tasks:
            return
        self.store.set_project_task_completed(self.project_name, str(item.data(Qt.ItemDataRole.UserRole)), item.checkState() == Qt.CheckState.Checked)
        self.context_changed.emit(); self.refresh()

    def _add_capture(self) -> None:
        try:
            self.store.add_capture(self.project_name, self.capture_input.text(), self.capture_kind_combo.currentText())
        except ValueError as error:
            QMessageBox.warning(self, "Captures", str(error)); return
        self.capture_input.clear(); self.context_changed.emit(); self.refresh()

    def _toggle_capture(self) -> None:
        selected = self.capture_list.currentItem()
        if selected is None:
            return
        capture_id = str(selected.data(Qt.ItemDataRole.UserRole))
        project = self.store.get_note("project", self.project_name)
        for capture in project.get("captures", []):
            if str(capture.get("id", "")) == capture_id:
                capture["resolved"] = not bool(capture.get("resolved", False))
                self.store.save(); self.context_changed.emit(); self.refresh(); return

    def _selected_event(self) -> dict[str, Any] | None:
        item = self.timeline_tree.currentItem()
        data = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        return data if isinstance(data, dict) else None

    def _timeline_open(self) -> None:
        event = self._selected_event(); detail = str(event.get("detail", "")) if event else ""
        if detail and Path(detail).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(detail))

    def _timeline_capture(self) -> None:
        event = self._selected_event()
        if event and event.get("event") == "capture_created":
            QMessageBox.information(self, "Capture", str(event.get("detail", "")))

    def _timeline_to_task(self) -> None:
        event = self._selected_event()
        if event and str(event.get("detail", "")).strip():
            self.store.add_project_task(self.project_name, str(event["detail"]))
            self.context_changed.emit(); self.refresh()

    def _timeline_pin(self) -> None:
        event = self._selected_event(); detail = str(event.get("detail", "")) if event else ""
        if detail:
            self.store.pin_project_resource(self.project_name, detail, "file" if Path(detail).exists() else "reference")
            self.context_changed.emit(); self.refresh()

    def _resume_workspace(self) -> None:
        opened = 0
        for index in range(self.restore_list.count()):
            item = self.restore_list.item(index)
            if item.checkState() != Qt.CheckState.Checked:
                continue
            resource = item.data(Qt.ItemDataRole.UserRole)
            location = str(resource.get("location", ""))
            if not location:
                continue
            resource_type = str(resource.get("type", ""))
            if resource_type == "note":
                self.note_requested.emit("project", self.project_name)
                opened += 1
                continue
            if resource_type == "task":
                self.tabs.setCurrentIndex(1)
                opened += 1
                continue
            url = QUrl(location) if resource_type == "url" else QUrl.fromLocalFile(location)
            if QDesktopServices.openUrl(url):
                opened += 1
        if opened:
            self.store.start_context_session(self.project_name, resumed=True)
            self.store.add_timeline_event("workspace_resumed", "project", self.project_name, f"{opened} resource(s)")
            self.context_changed.emit(); self.refresh()

    def _set_context_completed(self, completed: bool) -> None:
        self.store.set_context_completed(self.project_name, completed)
        self.context_changed.emit()
        self.refresh()

    def _resurfacing_action(self, action: str) -> None:
        item = self.resurfacing_list.currentItem()
        candidate = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not isinstance(candidate, dict):
            return
        item_id = str(candidate.get("id", ""))
        if action == "complete":
            if candidate.get("kind") == "task":
                self.store.set_project_task_completed(self.project_name, item_id, True)
            else:
                QMessageBox.information(self, "Smart Resurfacing", "Mark Complete is available for task items.")
                return
        else:
            self.store.set_resurfacing_feedback(self.project_name, item_id, action)
        self.context_changed.emit(); self.refresh()

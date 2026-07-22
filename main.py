from __future__ import annotations

import ctypes
import ctypes.wintypes
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QCloseEvent, QDesktopServices, QFont, QKeySequence, QPainter, QPixmap, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QInputDialog,
    QKeySequenceEdit,
    QSizePolicy,
    QSlider,
    QTabBar,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app_detector import ActiveAppDetector
from storage import COLOR_NAMES, NoteStore


APP_NAME = "ContextPad"
APP_VERSION = "1.0.0"


INFO_TEXT = """ContextPad usage

ContextPad keeps notes locally and can switch notes based on the app you are using.

Basic workflow
- Use Global Notes for general items such as Today, Ideas, and Urgent.
- Use App Notes for notes tied to an application such as VSCode, Chrome, Blender, or a game.
- Use Add to create a global note, app note, app sub-note, custom section, or section note.
- Current Active Window adds the currently detected app.
- App From Open Windows lists open app windows and supports a custom app name.
- Hover over a note or custom section and use the pencil button to rename it.
- Clearing the name in that rename dialog deletes the item after confirmation.
- Global Notes and App Notes section headers are fixed and cannot be deleted.

Auto Context
- When Auto Context is on, ContextPad checks the active Windows app and switches only to app notes you have already added.
- When you manually click a note, Auto Context turns off so your selected note stays open.
- Turn Auto Context back on when you want automatic app switching again.

Note modes
- Session notes are for temporary or day-to-day work.
- Persistent notes are for long-lived information that should stay attached to the note.
- Info is this help page and is read-only.

Tasks and recovery
- Add checkbox inserts a visual checkbox row.
- Click the checkbox or use Toggle checkbox to switch it between unfinished and finished.
- If an older session still has unfinished tasks, ContextPad shows a recovery banner with Resume and Dismiss.

Organization
- Pin marks important notes.
- Favorite sorts important app notes first.
- Color changes the note's left color strip.
- App goals appear above app notes and sub-notes.
- Recent shows recently opened notes.

Overlay, timeline, and time
- The Hotkey button changes the global Overlay shortcut.
- Press the hotkey to show ContextPad as an in-app overlay.
- Timeline shows today's opened, saved, and resumed activity.
- The time label tracks time spent on the selected note today.

Window and browser options
- Overlay keeps ContextPad on top with adjustable transparency.
- Browser URL mode creates browser-specific notes from the active browser window title.
- Browser URL mode does not read the raw address bar URL.

Storage
- Notes and settings are saved in notes.json.
- Hiding Global Notes only hides them from the sidebar; it does not delete data.
"""


INFO_SECTIONS = {
    "Overview": """ContextPad keeps notes locally and can switch notes based on the app you are using.

- Global Notes are for general items such as Today, Ideas, and Urgent.
- App Notes appear only when their matching app is the current detected app.
- Custom sections let you create your own sidebar groups.
- Notes and settings are saved locally under your Windows user data folder.""",
    "Adding and Organizing": """Use Add to create content.

- Current Active Window adds the currently detected app.
- App From Open Windows registers an app note from an open window. It will appear when that app becomes the current detected app.
- Global Note creates a general note.
- App Sub-Note creates a child note under an app.
- Custom Section creates a new sidebar section.
- Note In Custom Section creates a note inside a custom section.
- Right-click a section header to add a note directly inside that section.
- Drag Global Notes to reorder them.
- Hover over an editable item and click the pencil to rename it.
- Clearing the name in the rename dialog deletes it after confirmation.""",
    "Deleting Notes": """Use Bulk in the sidebar to select and delete multiple notes at once.

App Notes deleted in bulk also remove their sub-notes.

Built-in Global Notes and normal notes can be deleted, but built-in section headers such as Global Notes and App Notes cannot be deleted.

ContextPad asks for confirmation before deleting notes.""",
    "Writing Notes": """Session notes are for temporary or day-to-day work.

Persistent notes are for long-lived information that should stay attached to the note.

URLs typed into the editor are highlighted and can be clicked to open in your browser.

Use Add checkbox to insert a task row, then click the checkbox or use Toggle checkbox to switch it between unfinished and finished.""",
    "Attachments": """Use Add Music to attach audio files to the current note.

Use Add Media to attach photos or videos to the current note.

Attachments are copied into ContextPad's local data folder and shown as preview rows above the editor.

Photos show a thumbnail preview. Videos and music show media preview cards with file type details.

Double-click an attachment to open it with the default Windows app. Select an attachment and press Delete, or use the trash button on the row, to remove it from the note.""",
    "Context and Timeline": """Auto Context checks the active Windows app and switches only to the matching App Note you have already added manually.

ContextPad does not create App Notes automatically from detected windows.

The App Notes sidebar section only shows the current detected app's note. Other saved App Notes stay hidden until their app is active.

Manual note selection turns Auto Context off so your selection is not overwritten.

Timeline shows today's summary, focus time, task status, and detailed activity log.""",
    "Window Options": """Pin changes to Unpin when the current note is pinned.

Favorite changes to Unfavorite when the current App Note is favorited.

Overlay keeps ContextPad on top. Use the opacity slider beside Overlay to adjust transparency.

Hotkey changes the global Overlay shortcut. Press that shortcut to bring ContextPad up as an overlay.

Browser URL mode creates browser-specific notes from the active browser window title. It does not read the raw address bar URL.""",
}


COLOR_HEX = {
    "Slate": "#778391",
    "Blue": "#3f7bff",
    "Green": "#4fb477",
    "Amber": "#d79a33",
    "Rose": "#de6b80",
    "Violet": "#8b7cf6",
}


APP_STYLE = """
QMainWindow, QWidget {
    background: #111418;
    color: #e8edf2;
    font-family: "Segoe UI", "Inter", Arial, sans-serif;
    font-size: 14px;
}

QFrame#topBar, QFrame#sidebar, QFrame#editorPanel, QFrame#recoveryBanner {
    background: #171b21;
    border: 1px solid #262d36;
    border-radius: 14px;
}

QFrame#recoveryBanner {
    background: #1d2119;
    border-color: #46562f;
}

QLabel#appTitle {
    color: #f7f9fb;
    font-size: 20px;
    font-weight: 700;
}

QLabel#noteTitle {
    color: #f7f9fb;
    font-size: 18px;
    font-weight: 650;
}

QLabel#mutedLabel, QLabel#currentAppLabel, QLabel#timeLabel {
    color: #9ba7b5;
}

QLabel#saveStatus {
    color: #9bc8ac;
    background: #16251e;
    border: 1px solid #274735;
    border-radius: 10px;
    padding: 6px 10px;
}

QCheckBox {
    color: #d9e1ea;
    spacing: 8px;
}

QCheckBox::indicator {
    width: 38px;
    height: 20px;
    border-radius: 10px;
    background: #313945;
    border: 1px solid #485362;
}

QCheckBox::indicator:checked {
    background: #3f7bff;
    border: 1px solid #6d9aff;
}

QPushButton {
    background: #202833;
    color: #e8edf2;
    border: 1px solid #344050;
    border-radius: 10px;
    padding: 8px 12px;
    font-weight: 600;
}

QPushButton:hover {
    background: #263140;
    border-color: #46556a;
}

QPushButton:pressed {
    background: #1b2230;
}

QPushButton[active="true"] {
    background: #2f6fed;
    border-color: #6d9aff;
    color: #ffffff;
}

QPushButton#sidebarEditButton {
    background: #202833;
    color: #e8edf2;
    border: 1px solid #344050;
    border-radius: 8px;
    padding: 0;
    font-size: 14px;
    font-weight: 700;
}

QPushButton#sidebarEditButton:hover {
    background: #2a3442;
    border-color: #53657c;
}

QPushButton#attachmentTrashButton {
    background: #202833;
    color: #f3c4c4;
    border: 1px solid #3b4656;
    border-radius: 8px;
    padding: 0;
    font-size: 14px;
    font-weight: 700;
}

QPushButton#attachmentTrashButton:hover {
    background: #46242a;
    border-color: #b35b68;
    color: #ffffff;
}

QFrame#attachmentRow {
    background: transparent;
}

QLabel#attachmentPreview {
    background: #111418;
    color: #9fb1c5;
    border: 1px solid #2a333f;
    border-radius: 8px;
    font-weight: 700;
}

QTreeWidget {
    background: transparent;
    border: none;
    outline: none;
    padding: 8px 4px;
}

QTreeWidget::item {
    min-height: 34px;
    border-radius: 8px;
    padding: 7px 10px;
    margin: 2px 4px;
    color: #9fb1c5;
}

QTreeWidget::item:hover:!selected {
    background: transparent;
    color: #edf3f8;
}

QTreeWidget::item:selected,
QTreeWidget::item:selected:active,
QTreeWidget::item:selected:!active {
    background: transparent;
    color: #ffffff;
}

QTreeWidget::item:disabled {
    color: #778391;
    background: transparent;
    font-weight: 700;
}

QTreeView::branch {
    background: transparent;
}

QTreeView::branch:hover,
QTreeView::branch:selected {
    background: transparent;
}

QTextEdit {
    background: #111418;
    color: #eef3f8;
    border: 1px solid #2a333f;
    border-radius: 14px;
    padding: 16px;
    selection-background-color: #2f6fed;
    selection-color: #ffffff;
    font-size: 15px;
}

QTextEdit:focus, QLineEdit:focus {
    border: 1px solid #3f7bff;
}

QDialog {
    background: #111418;
}

QListWidget {
    background: #171b21;
    color: #e8edf2;
    border: 1px solid #2a333f;
    border-radius: 12px;
    padding: 6px;
}

QListWidget::item {
    border-radius: 8px;
    padding: 4px;
}

QListWidget::item:hover {
    background: #202833;
}

QListWidget::item:selected {
    background: #2f6fed;
    color: #ffffff;
}

QLineEdit, QComboBox {
    background: #171b21;
    color: #eef3f8;
    border: 1px solid #2a333f;
    border-radius: 10px;
    padding: 8px 10px;
    selection-background-color: #2f6fed;
}

QTabBar::tab {
    background: #202833;
    color: #cfd8e3;
    border: 1px solid #344050;
    border-radius: 10px;
    padding: 8px 14px;
    margin-right: 6px;
}

QTabBar::tab:selected {
    background: #2f6fed;
    color: #ffffff;
    border-color: #6d9aff;
}
"""


class GlobalHotkey(QObject):
    activated = Signal()
    registration_changed = Signal(bool, str)

    KEY_CODES = {
        "SPACE": 0x20,
        "TAB": 0x09,
        "ENTER": 0x0D,
        "RETURN": 0x0D,
        "ESC": 0x1B,
        "ESCAPE": 0x1B,
        "BACKSPACE": 0x08,
        "DELETE": 0x2E,
        "INSERT": 0x2D,
        "HOME": 0x24,
        "END": 0x23,
        "PAGEUP": 0x21,
        "PAGEDOWN": 0x22,
        "UP": 0x26,
        "DOWN": 0x28,
        "LEFT": 0x25,
        "RIGHT": 0x27,
    }

    def __init__(self, sequence: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._registered = False
        self._hotkey_id = 0xC0DE
        self.sequence = sequence
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)
        self.register(sequence)

    def register(self, sequence: str) -> bool:
        self.unregister()
        self.sequence = sequence.strip() or "Ctrl+Alt+Space"

        if sys.platform != "win32":
            self.registration_changed.emit(False, "Global hotkeys are only available on Windows.")
            return False

        parsed = self._parse_sequence(self.sequence)
        if parsed is None:
            self.registration_changed.emit(False, f"Unsupported hotkey: {self.sequence}")
            return False

        modifiers, key_code = parsed

        user32 = ctypes.windll.user32
        self._registered = bool(user32.RegisterHotKey(None, self._hotkey_id, modifiers, key_code))
        if self._registered:
            self._timer.start()
            self.registration_changed.emit(True, self.sequence)
        else:
            self.registration_changed.emit(False, f"Could not register hotkey: {self.sequence}")
        return self._registered

    def current_sequence(self) -> str:
        return self.sequence

    def is_registered(self) -> bool:
        return self._registered

    def _poll(self) -> None:
        if not self._registered:
            return

        user32 = ctypes.windll.user32
        msg = ctypes.wintypes.MSG()
        WM_HOTKEY = 0x0312
        PM_REMOVE = 0x0001
        while user32.PeekMessageW(ctypes.byref(msg), None, WM_HOTKEY, WM_HOTKEY, PM_REMOVE):
            if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                self.activated.emit()

    def unregister(self) -> None:
        if self._registered and sys.platform == "win32":
            ctypes.windll.user32.UnregisterHotKey(None, self._hotkey_id)
            self._registered = False
        self._timer.stop()

    @classmethod
    def _parse_sequence(cls, sequence: str) -> tuple[int, int] | None:
        parts = [part.strip() for part in sequence.replace(" ", "").split("+") if part.strip()]
        if not parts:
            return None

        modifiers = 0
        key_name = ""
        for part in parts:
            upper = part.upper()
            if upper in {"CTRL", "CONTROL"}:
                modifiers |= 0x0002
            elif upper == "ALT":
                modifiers |= 0x0001
            elif upper == "SHIFT":
                modifiers |= 0x0004
            elif upper in {"WIN", "META", "WINDOWS"}:
                modifiers |= 0x0008
            else:
                key_name = upper

        if not key_name:
            return None

        key_code = cls._key_code(key_name)
        if key_code is None:
            return None
        return modifiers, key_code

    @classmethod
    def _key_code(cls, key_name: str) -> int | None:
        if key_name in cls.KEY_CODES:
            return cls.KEY_CODES[key_name]
        if len(key_name) == 1 and key_name.isalpha():
            return ord(key_name)
        if len(key_name) == 1 and key_name.isdigit():
            return ord(key_name)
        if key_name.startswith("F") and key_name[1:].isdigit():
            number = int(key_name[1:])
            if 1 <= number <= 24:
                return 0x6F + number
        return None


class CheckableTextEdit(QTextEdit):
    checkbox_toggled = Signal()

    OPEN_BOX = "☐"
    DONE_BOX = "☑"
    LEGACY_OPEN = "- [ ] "
    LEGACY_DONE = "- [x] "
    LEGACY_DONE_UPPER = "- [X] "
    URL_RE = re.compile(r"https?://[^\s<>()]+|www\.[^\s<>()]+", re.IGNORECASE)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.textChanged.connect(self._highlight_urls)

    def mouseMoveEvent(self, event) -> None:
        if not self.isReadOnly() and event.position().x() <= 46:
            cursor = self.cursorForPosition(event.position().toPoint())
            if self._block_has_checkbox(cursor):
                self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        elif self._url_at_position(event.position().toPoint()):
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if not self.isReadOnly() and event.position().x() <= 46:
            cursor = self.cursorForPosition(event.position().toPoint())
            if self._toggle_block(cursor):
                self.checkbox_toggled.emit()
                return
        url = self._url_at_position(event.position().toPoint())
        if url:
            if not url.lower().startswith(("http://", "https://")):
                url = f"https://{url}"
            QDesktopServices.openUrl(QUrl(url))
            return
        super().mousePressEvent(event)

    def insert_checkbox(self) -> None:
        cursor = self.textCursor()
        prefix = "" if cursor.atBlockStart() else "\n"
        cursor.insertText(f"{prefix}{self.OPEN_BOX} ")
        self.setTextCursor(cursor)
        self.setFocus()

    def toggle_current_checkbox(self) -> bool:
        return self._toggle_block(self.textCursor(), create_if_missing=True)

    def _toggle_block(self, cursor: QTextCursor, create_if_missing: bool = False) -> bool:
        cursor.select(QTextCursor.SelectionType.LineUnderCursor)
        line = cursor.selectedText()
        leading = line[: len(line) - len(line.lstrip())]
        stripped = line.lstrip()

        replacements = (
            (self.OPEN_BOX + " ", self.DONE_BOX + " "),
            (self.DONE_BOX + " ", self.OPEN_BOX + " "),
            (self.LEGACY_OPEN, self.DONE_BOX + " "),
            (self.LEGACY_DONE, self.OPEN_BOX + " "),
            (self.LEGACY_DONE_UPPER, self.OPEN_BOX + " "),
        )

        for old, new in replacements:
            if stripped.startswith(old):
                cursor.insertText(leading + new + stripped[len(old):])
                self.setTextCursor(cursor)
                return True

        if create_if_missing:
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cursor.insertText(f"{self.OPEN_BOX} ")
            self.setTextCursor(cursor)
            return True

        return False

    def _block_has_checkbox(self, cursor: QTextCursor) -> bool:
        cursor.select(QTextCursor.SelectionType.LineUnderCursor)
        stripped = cursor.selectedText().lstrip()
        return stripped.startswith(
            (
                self.OPEN_BOX + " ",
                self.DONE_BOX + " ",
                self.LEGACY_OPEN,
                self.LEGACY_DONE,
                self.LEGACY_DONE_UPPER,
            )
        )

    def _highlight_urls(self) -> None:
        selections = []
        fmt = QTextCharFormat()
        fmt.setForeground(QColor("#74a7ff"))
        fmt.setFontUnderline(True)

        text = self.toPlainText()
        for match in self.URL_RE.finditer(text):
            cursor = QTextCursor(self.document())
            cursor.setPosition(match.start())
            cursor.setPosition(match.end(), QTextCursor.MoveMode.KeepAnchor)
            selection = QTextEdit.ExtraSelection()
            selection.cursor = cursor
            selection.format = fmt
            selections.append(selection)
        self.setExtraSelections(selections)

    def _url_at_position(self, point) -> str:
        cursor = self.cursorForPosition(point)
        position = cursor.position()
        text = self.toPlainText()
        for match in self.URL_RE.finditer(text):
            if match.start() <= position <= match.end():
                return match.group(0).rstrip(".,;:")
        return ""


class NoteEditorController(QObject):
    status_changed = Signal(str)
    note_saved = Signal()

    def __init__(self, store: NoteStore, editor: QTextEdit) -> None:
        super().__init__()
        self.store = store
        self.editor = editor
        self.current_note_type = ""
        self.current_note_name = ""
        self.current_mode = "session"
        self.last_note_mode = "session"
        self.dirty = False
        self.last_saved_at: datetime | None = None

        self.autosave_timer = QTimer(self)
        self.autosave_timer.setSingleShot(True)
        self.autosave_timer.setInterval(650)
        self.autosave_timer.timeout.connect(self.save_now)

        self.status_timer = QTimer(self)
        self.status_timer.setInterval(1000)
        self.status_timer.timeout.connect(self._emit_status)
        self.status_timer.start()

        self.editor.textChanged.connect(self._on_text_changed)

    def load_note(self, note_type: str, note_name: str, mode: str) -> None:
        self.save_now()
        self.current_note_type = note_type
        self.current_note_name = note_name
        self.current_mode = mode
        note = self.store.get_note(note_type, note_name)

        self.editor.blockSignals(True)
        self.editor.setPlainText(self.store.note_content(note_type, note_name, mode))
        self.editor.blockSignals(False)
        if hasattr(self.editor, "_highlight_urls"):
            self.editor._highlight_urls()

        self.dirty = False
        self.last_saved_at = self._parse_saved_time(note.get("updated_at", ""))
        self._emit_status()

    def save_now(self) -> None:
        if not self.current_note_type or not self.current_note_name or not self.dirty:
            return

        self.store.update_note(
            self.current_note_type,
            self.current_note_name,
            self.current_mode,
            self.editor.toPlainText(),
        )
        self.store.add_timeline_event(
            "saved",
            self.current_note_type,
            self.current_note_name,
            self.current_mode,
        )
        self.dirty = False
        self.last_saved_at = datetime.now()
        self.autosave_timer.stop()
        self._emit_status()
        self.note_saved.emit()

    def _on_text_changed(self) -> None:
        if not self.current_note_type or not self.current_note_name:
            return

        self.dirty = True
        self.status_changed.emit("Unsaved")
        self.autosave_timer.start()

    def _emit_status(self) -> None:
        self.status_changed.emit(self.status_text())

    def status_text(self) -> str:
        if self.dirty:
            return "Unsaved"
        if self.last_saved_at is None:
            return "Saved"

        elapsed = int((datetime.now() - self.last_saved_at).total_seconds())
        if elapsed < 2:
            return "Saved"
        if elapsed < 60:
            return f"Saved {elapsed} seconds ago"
        minutes = elapsed // 60
        if minutes == 1:
            return "Saved 1 minute ago"
        if minutes < 60:
            return f"Saved {minutes} minutes ago"
        return self.last_saved_at.strftime("Saved %Y-%m-%d %H:%M")

    @staticmethod
    def _parse_saved_time(value: str) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None


class AppPickerDialog(QDialog):
    def __init__(self, app_names: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add App Note")
        self.setMinimumSize(380, 460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title = QLabel("Select an app")
        title.setObjectName("noteTitle")
        layout.addWidget(title)

        hint = QLabel("Choose an open app, or type a custom name.")
        hint.setObjectName("mutedLabel")
        layout.addWidget(hint)

        self.app_list = QListWidget()
        for app_name in app_names:
            self.app_list.addItem(QListWidgetItem(app_name))
        self.app_list.itemDoubleClicked.connect(lambda _: self.accept())
        layout.addWidget(self.app_list, 1)

        self.custom_name_input = QLineEdit()
        self.custom_name_input.setPlaceholderText("Custom app name")
        layout.addWidget(self.custom_name_input)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if self.app_list.count():
            self.app_list.setCurrentRow(0)

    def selected_app_name(self) -> str:
        custom_name = self.custom_name_input.text().strip()
        if custom_name:
            return custom_name
        selected_items = self.app_list.selectedItems()
        return selected_items[0].text().strip() if selected_items else ""


class AddDialog(QDialog):
    add_current_app_requested = Signal()
    add_open_app_requested = Signal()
    add_global_requested = Signal()
    add_subnote_requested = Signal()
    add_section_requested = Signal()
    add_section_note_requested = Signal()
    add_music_requested = Signal()
    add_media_requested = Signal()

    def __init__(self, active_app_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add")
        self.setMinimumSize(380, 440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title = QLabel("Add")
        title.setObjectName("noteTitle")
        layout.addWidget(title)

        hint = QLabel("Choose what to add to ContextPad.")
        hint.setObjectName("mutedLabel")
        layout.addWidget(hint)

        current_app_button = QPushButton(f"Current Active Window: {active_app_name}")
        current_app_button.clicked.connect(self._add_current_app)
        layout.addWidget(current_app_button)

        open_app_button = QPushButton("App From Open Windows")
        open_app_button.clicked.connect(self._add_open_app)
        layout.addWidget(open_app_button)

        global_button = QPushButton("Global Note")
        global_button.clicked.connect(self._add_global)
        layout.addWidget(global_button)

        subnote_button = QPushButton("App Sub-Note")
        subnote_button.clicked.connect(self._add_subnote)
        layout.addWidget(subnote_button)

        section_button = QPushButton("Custom Section")
        section_button.clicked.connect(self._add_section)
        layout.addWidget(section_button)

        section_note_button = QPushButton("Note In Custom Section")
        section_note_button.clicked.connect(self._add_section_note)
        layout.addWidget(section_note_button)

        music_button = QPushButton("Add Music")
        music_button.clicked.connect(self._add_music)
        layout.addWidget(music_button)

        media_button = QPushButton("Add Media")
        media_button.clicked.connect(self._add_media)
        layout.addWidget(media_button)

        close_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        close_buttons.rejected.connect(self.reject)
        layout.addWidget(close_buttons)

    def _add_current_app(self) -> None:
        self.add_current_app_requested.emit()
        self.accept()

    def _add_open_app(self) -> None:
        self.add_open_app_requested.emit()
        self.accept()

    def _add_global(self) -> None:
        self.add_global_requested.emit()
        self.accept()

    def _add_subnote(self) -> None:
        self.add_subnote_requested.emit()
        self.accept()

    def _add_section(self) -> None:
        self.add_section_requested.emit()
        self.accept()

    def _add_section_note(self) -> None:
        self.add_section_note_requested.emit()
        self.accept()

    def _add_music(self) -> None:
        self.add_music_requested.emit()
        self.accept()

    def _add_media(self) -> None:
        self.add_media_requested.emit()
        self.accept()


class SidebarTree(QTreeWidget):
    """Paint row backgrounds across the full sidebar width."""

    global_order_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hovered_item: QTreeWidgetItem | None = None

    def mouseMoveEvent(self, event) -> None:
        previous = self._hovered_item
        self._hovered_item = self.itemAt(event.position().toPoint())
        if previous is not self._hovered_item:
            for item in (previous, self._hovered_item):
                if item is not None:
                    self.viewport().update(self.visualItemRect(item))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        previous = self._hovered_item
        self._hovered_item = None
        if previous is not None:
            self.viewport().update(self.visualItemRect(previous))
        super().leaveEvent(event)

    def dropEvent(self, event) -> None:
        super().dropEvent(event)
        self.global_order_changed.emit()

    def drawRow(self, painter: QPainter, option, index) -> None:
        item = self.itemFromIndex(index)
        selectable = bool(item and item.flags() & Qt.ItemFlag.ItemIsSelectable)
        selected = self.selectionModel().isSelected(index)
        hovered = selectable and item is self._hovered_item

        if selected or hovered:
            rect = option.rect
            rect.setX(2)
            rect.setWidth(self.viewport().width() - 4)
            rect = rect.adjusted(0, 2, 0, -2)
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#2f6fed" if selected else "#202833"))
            painter.drawRoundedRect(rect, 8, 8)
            painter.restore()

        super().drawRow(painter, option, index)


class AttachmentList(QListWidget):
    delete_pressed = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Delete:
            self.delete_pressed.emit()
            return
        super().keyPressEvent(event)


class AttachmentRow(QFrame):
    delete_requested = Signal(str)

    IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
    VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
    MUSIC_EXTENSIONS = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"}

    def __init__(self, attachment: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.attachment = attachment
        self.setObjectName("attachmentRow")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 5)
        layout.setSpacing(10)

        path = str(attachment.get("path", ""))
        name = str(attachment.get("name", "")) or Path(path).name
        attachment_type = str(attachment.get("type", "file")).title()

        preview = QLabel()
        preview.setObjectName("attachmentPreview")
        preview.setFixedSize(58, 44)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._set_preview(preview, path, attachment_type)
        layout.addWidget(preview)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)

        name_label = QLabel(name)
        name_label.setWordWrap(False)
        text_layout.addWidget(name_label)

        type_label = QLabel(self._detail_text(path, attachment_type))
        type_label.setObjectName("mutedLabel")
        text_layout.addWidget(type_label)
        layout.addLayout(text_layout, 1)

        trash_button = QPushButton("🗑")
        trash_button.setObjectName("attachmentTrashButton")
        trash_button.setToolTip("Delete attachment")
        trash_button.setFixedSize(30, 30)
        trash_button.clicked.connect(lambda: self.delete_requested.emit(path))
        layout.addWidget(trash_button)

    def _set_preview(self, label: QLabel, path: str, attachment_type: str) -> None:
        suffix = Path(path).suffix.casefold()
        if suffix in self.IMAGE_EXTENSIONS:
            pixmap = QPixmap(path)
            if not pixmap.isNull():
                label.setPixmap(
                    pixmap.scaled(
                        QSize(58, 44),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                return
            label.setText("IMG")
            return
        if suffix in self.VIDEO_EXTENSIONS:
            label.setText("VID")
            return
        if suffix in self.MUSIC_EXTENSIONS or attachment_type.lower() == "music":
            label.setText("AUD")
            return
        label.setText("FILE")

    def _detail_text(self, path: str, attachment_type: str) -> str:
        suffix = Path(path).suffix.upper().lstrip(".") or "File"
        return f"{attachment_type} - {suffix}"


class BulkDeleteDialog(QDialog):
    def __init__(self, notes: list[tuple[str, str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Bulk Delete")
        self.setMinimumSize(430, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title = QLabel("Bulk Delete")
        title.setObjectName("noteTitle")
        layout.addWidget(title)

        hint = QLabel("Select notes to delete. App Notes include their sub-notes.")
        hint.setObjectName("mutedLabel")
        layout.addWidget(hint)

        self.note_list = QListWidget()
        for note_type, note_name, label in notes:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, (note_type, note_name))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.note_list.addItem(item)
        layout.addWidget(self.note_list, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_notes(self) -> list[tuple[str, str]]:
        selected = []
        for index in range(self.note_list.count()):
            item = self.note_list.item(index)
            if item.checkState() == Qt.CheckState.Checked:
                note_type, note_name = item.data(Qt.ItemDataRole.UserRole)
                selected.append((str(note_type), str(note_name)))
        return selected


class TimelineDialog(QDialog):
    ACTION_LABELS = {
        "opened": "Opened",
        "saved": "Saved",
        "session_resumed": "Resumed Session",
        "created": "Created",
        "renamed": "Renamed",
        "pinned": "Pinned",
        "unpinned": "Unpinned",
        "favorited": "Favorited",
        "unfavorited": "Unfavorited",
        "color_changed": "Changed Color",
        "goal_updated": "Updated Goal",
        "checkbox_added": "Added Checkbox",
        "checkbox_toggled": "Toggled Checkbox",
        "deleted": "Deleted",
        "attachment_added": "Added Attachment",
        "attachment_deleted": "Deleted Attachment",
    }

    def __init__(self, store: NoteStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Context Timeline")
        self.setMinimumSize(680, 620)
        self.store = store

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title = QLabel("Today")
        title.setObjectName("noteTitle")
        layout.addWidget(title)

        self.report = QTextEdit()
        self.report.setReadOnly(True)
        self.report.setPlainText(self._build_report())
        self.report.moveCursor(QTextCursor.MoveOperation.Start)
        layout.addWidget(self.report, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _build_report(self) -> str:
        events = self.store.todays_timeline()
        work_entries = self.store.todays_work_entries()
        task_stats = self.store.todays_task_stats()

        opened_notes = {
            (event.get("type", ""), event.get("name", ""))
            for event in events
            if event.get("event") == "opened"
        }
        save_count = sum(1 for event in events if event.get("event") == "saved")
        total_work_seconds = sum(entry["seconds"] for entry in work_entries)
        open_tasks = sum(item["open"] for item in task_stats)
        done_tasks = sum(item["done"] for item in task_stats)

        lines = [
            "Summary",
            f"- Events recorded: {len(events)}",
            f"- Notes opened: {len(opened_notes)}",
            f"- Saves: {save_count}",
            f"- Focus time: {self._format_duration(total_work_seconds)}",
            f"- Tasks: {done_tasks} done, {open_tasks} unfinished",
            "",
            "Focus Time",
        ]

        if work_entries:
            for entry in work_entries[:10]:
                lines.append(f"- {self._format_duration(entry['seconds'])}  {entry['display']}")
        else:
            lines.append("- No tracked work time yet.")

        lines.extend(["", "Task Status"])
        if task_stats:
            for item in task_stats[:12]:
                lines.append(
                    f"- {item['display']}: {item['done']}/{item['total']} done, {item['open']} unfinished"
                )
        else:
            lines.append("- No checkbox tasks found in session notes.")

        lines.extend(["", "Activity Log"])
        if events:
            previous_time: datetime | None = None
            for event in sorted(events, key=lambda item: str(item.get("timestamp", "")), reverse=True):
                current_time = self._parse_timestamp(str(event.get("timestamp", "")))
                gap = ""
                if current_time is not None and previous_time is not None:
                    delta = int((previous_time - current_time).total_seconds())
                    if delta >= 300:
                        gap = f"  (+{self._format_duration(delta)} gap)"
                previous_time = current_time or previous_time

                timestamp = str(event.get("timestamp", ""))[11:19] or "--:--:--"
                action = self.ACTION_LABELS.get(str(event.get("event", "")), str(event.get("event", "")).replace("_", " ").title())
                note_type = str(event.get("type", ""))
                name = str(event.get("name", ""))
                note = self.store.display_name(note_type, name) if name else "Unknown"
                detail = str(event.get("detail", ""))
                detail_text = f" [{detail}]" if detail else ""
                lines.append(f"- {timestamp}  {action}: {note}{detail_text}{gap}")
        else:
            lines.append("- No activity recorded today.")

        return "\n".join(lines)

    @staticmethod
    def _format_duration(seconds: int) -> str:
        seconds = max(0, int(seconds))
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        if hours:
            return f"{hours}h {minutes}m"
        if minutes:
            return f"{minutes}m"
        return f"{seconds}s"

    @staticmethod
    def _parse_timestamp(value: str) -> datetime | None:
        try:
            return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None


class HotkeySettingsDialog(QDialog):
    def __init__(self, current_sequence: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Hotkey Settings")
        self.setMinimumSize(420, 210)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(12)

        title = QLabel("Overlay Hotkey")
        title.setObjectName("noteTitle")
        layout.addWidget(title)

        hint = QLabel("Press a shortcut such as Ctrl+Alt+Space or Ctrl+Shift+K.")
        hint.setObjectName("mutedLabel")
        layout.addWidget(hint)

        self.sequence_edit = QKeySequenceEdit()
        self.sequence_edit.setKeySequence(QKeySequence(current_sequence))
        layout.addWidget(self.sequence_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
            | QDialogButtonBox.StandardButton.Save
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        restore_button = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        restore_button.clicked.connect(self._restore_default)
        layout.addWidget(buttons)

    def selected_sequence(self) -> str:
        sequence = self.sequence_edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        return (sequence.split(",")[0].strip() if sequence else "") or "Ctrl+Alt+Space"

    def _restore_default(self) -> None:
        self.sequence_edit.setKeySequence(QKeySequence("Ctrl+Alt+Space"))


class DragHeader(QFrame):
    def __init__(self, target: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.target = target
        self._drag_offset = None
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.target.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None:
            self.target.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class OverlayWindow(QWidget):
    def __init__(self, store: NoteStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.note_type = ""
        self.note_name = ""
        self.mode = "session"
        self._loading = False
        self.setWindowTitle(f"{APP_NAME} Overlay")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
        )
        self.resize(430, 360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)

        self.header_bar = DragHeader(self)
        header = QHBoxLayout()
        self.header_bar.setLayout(header)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        self.title_label = QLabel(APP_NAME)
        self.title_label.setObjectName("noteTitle")
        self.title_label.setCursor(Qt.CursorShape.SizeAllCursor)
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        header.addWidget(self.title_label, 1)

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.hide)
        header.addWidget(close_button)
        layout.addWidget(self.header_bar)

        self.context_label = QLabel("")
        self.context_label.setObjectName("mutedLabel")
        layout.addWidget(self.context_label)

        self.editor = CheckableTextEdit()
        self.editor.setPlaceholderText("Select a note to edit in overlay...")
        self.editor.textChanged.connect(self._on_text_changed)
        layout.addWidget(self.editor, 1)

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(350)
        self.save_timer.timeout.connect(self.save_now)

    def show_note(self, note_type: str, note_name: str, mode: str, opacity: float) -> None:
        self.save_now()
        self.note_type = note_type
        self.note_name = note_name
        self.mode = mode if mode in {"session", "persistent"} else "session"

        self._loading = True
        if note_type and note_name:
            self.title_label.setText(self.store.display_name(note_type, note_name))
            self.context_label.setText(f"{mode.title()} Overlay")
            self.editor.setReadOnly(False)
            self.editor.setPlainText(self.store.note_content(note_type, note_name, self.mode))
        else:
            self.title_label.setText(APP_NAME)
            self.context_label.setText("No note selected")
            self.editor.setReadOnly(True)
            self.editor.setPlainText("")
        self._loading = False

        self.setWindowOpacity(max(0.6, min(1.0, opacity)))
        self.show()
        self.raise_()
        self.activateWindow()

    def save_now(self) -> None:
        if not self.note_type or not self.note_name or self._loading or self.editor.isReadOnly():
            return
        self.store.update_note(self.note_type, self.note_name, self.mode, self.editor.toPlainText())

    def hideEvent(self, event) -> None:
        self.save_now()
        super().hideEvent(event)

    def _on_text_changed(self) -> None:
        if not self._loading:
            self.save_timer.start()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.store = NoteStore()
        self.detector = ActiveAppDetector()
        self.current_detected_app = "Unknown App"
        self.current_note_type = ""
        self.current_note_name = ""
        self.current_mode = "session"
        self.sidebar_items: dict[tuple[str, str], QTreeWidgetItem] = {}
        self.sidebar_edit_item: QTreeWidgetItem | None = None
        self.recent_buttons: list[QPushButton] = []
        self.work_started_at = time.monotonic()
        self.overlay_window: OverlayWindow | None = None

        self.setWindowTitle(APP_NAME)
        self.resize(1220, 760)
        self.setMinimumSize(980, 600)

        self._build_ui()

        self.editor_controller = NoteEditorController(self.store, self.editor)
        self.editor_controller.status_changed.connect(self.save_status_label.setText)
        self.editor_controller.note_saved.connect(self._after_note_saved)

        overlay_hotkey = self._overlay_hotkey_sequence()
        self.hotkey = GlobalHotkey(overlay_hotkey, self)
        self.hotkey.activated.connect(self._show_overlay_from_hotkey)
        self.hotkey.registration_changed.connect(self._on_hotkey_registration_changed)
        if self.hotkey.is_registered():
            self._on_hotkey_registration_changed(True, self.hotkey.current_sequence())
        else:
            self.hotkey.register(overlay_hotkey)

        self._load_settings_into_controls()
        self._poll_active_app()
        self._rebuild_sidebar()

        if self.store.settings().get("auto_context", True):
            if not self._switch_to_app_note(self.current_detected_app):
                self._select_initial_note()
        else:
            self._select_initial_note()

        self.detect_timer = QTimer(self)
        self.detect_timer.setInterval(1000)
        self.detect_timer.timeout.connect(self._poll_active_app)
        self.detect_timer.start()

        self.work_timer = QTimer(self)
        self.work_timer.setInterval(30000)
        self.work_timer.timeout.connect(self._commit_work_time)
        self.work_timer.start()

    def _build_ui(self) -> None:
        central = QWidget()
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(18, 18, 18, 18)
        root_layout.setSpacing(14)

        top_bar = QFrame()
        top_bar.setObjectName("topBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(18, 12, 18, 12)
        top_layout.setSpacing(14)

        self.title_label = QLabel(APP_NAME)
        self.title_label.setObjectName("appTitle")
        top_layout.addWidget(self.title_label)

        self.current_app_label = QLabel("Active: Unknown App")
        self.current_app_label.setObjectName("currentAppLabel")
        self.current_app_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        top_layout.addWidget(self.current_app_label)

        self.auto_context_check = QCheckBox("Auto Context")
        self.auto_context_check.toggled.connect(self._on_auto_context_toggled)
        top_layout.addWidget(self.auto_context_check)

        self.global_notes_check = QCheckBox("Global Notes")
        self.global_notes_check.toggled.connect(self._on_global_notes_toggled)
        top_layout.addWidget(self.global_notes_check)

        self.browser_context_check = QCheckBox("Browser URL")
        self.browser_context_check.toggled.connect(self._on_browser_context_toggled)
        top_layout.addWidget(self.browser_context_check)

        self.overlay_check = QCheckBox("Overlay")
        self.overlay_check.toggled.connect(self._on_overlay_toggled)
        top_layout.addWidget(self.overlay_check)

        self.overlay_opacity_label = QLabel("94%")
        self.overlay_opacity_label.setObjectName("mutedLabel")
        top_layout.addWidget(self.overlay_opacity_label)

        self.overlay_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.overlay_opacity_slider.setRange(60, 100)
        self.overlay_opacity_slider.setFixedWidth(96)
        self.overlay_opacity_slider.valueChanged.connect(self._on_overlay_opacity_changed)
        top_layout.addWidget(self.overlay_opacity_slider)

        self.hotkey_button = QPushButton("Hotkey")
        self.hotkey_button.clicked.connect(self._open_hotkey_settings)
        top_layout.addWidget(self.hotkey_button)

        self.save_status_label = QLabel("Saved")
        self.save_status_label.setObjectName("saveStatus")
        top_layout.addWidget(self.save_status_label)
        root_layout.addWidget(top_bar)

        body_layout = QHBoxLayout()
        body_layout.setSpacing(14)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(310)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 12, 12, 12)
        sidebar_layout.setSpacing(8)

        sidebar_header = QHBoxLayout()
        sidebar_title = QLabel("Notes")
        sidebar_title.setObjectName("noteTitle")
        sidebar_header.addWidget(sidebar_title)
        sidebar_header.addStretch()

        self.timeline_button = QPushButton("Timeline")
        self.timeline_button.clicked.connect(self._open_timeline)
        sidebar_header.addWidget(self.timeline_button)

        self.add_button = QPushButton("Add")
        self.add_button.clicked.connect(self._open_add_dialog)
        sidebar_header.addWidget(self.add_button)

        self.bulk_delete_button = QPushButton("Bulk")
        self.bulk_delete_button.clicked.connect(self._open_bulk_delete_dialog)
        sidebar_header.addWidget(self.bulk_delete_button)
        sidebar_layout.addLayout(sidebar_header)

        self.sidebar_tree = SidebarTree()
        self.sidebar_tree.setHeaderHidden(True)
        self.sidebar_tree.setColumnCount(1)
        self.sidebar_tree.setAllColumnsShowFocus(True)
        self.sidebar_tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.sidebar_tree.setDragEnabled(True)
        self.sidebar_tree.setAcceptDrops(True)
        self.sidebar_tree.setDropIndicatorShown(True)
        self.sidebar_tree.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.sidebar_tree.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.sidebar_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.sidebar_tree.setIndentation(14)
        self.sidebar_tree.setMouseTracking(True)
        self.sidebar_tree.itemClicked.connect(self._on_sidebar_item_clicked)
        self.sidebar_tree.customContextMenuRequested.connect(self._open_sidebar_context_menu)
        self.sidebar_tree.global_order_changed.connect(self._sync_global_note_order_from_sidebar)
        sidebar_layout.addWidget(self.sidebar_tree)
        self.sidebar_tree.viewport().installEventFilter(self)

        self.sidebar_edit_button = QPushButton("✎", self.sidebar_tree.viewport())
        self.sidebar_edit_button.setObjectName("sidebarEditButton")
        self.sidebar_edit_button.setFixedSize(28, 28)
        self.sidebar_edit_button.hide()
        self.sidebar_edit_button.clicked.connect(self._edit_hovered_sidebar_item)
        body_layout.addWidget(sidebar)

        editor_panel = QFrame()
        editor_panel.setObjectName("editorPanel")
        editor_layout = QVBoxLayout(editor_panel)
        editor_layout.setContentsMargins(16, 16, 16, 16)
        editor_layout.setSpacing(12)

        self.recovery_banner = QFrame()
        self.recovery_banner.setObjectName("recoveryBanner")
        recovery_layout = QHBoxLayout(self.recovery_banner)
        recovery_layout.setContentsMargins(12, 10, 12, 10)
        self.recovery_label = QLabel("")
        recovery_layout.addWidget(self.recovery_label, 1)
        self.resume_button = QPushButton("Resume")
        self.resume_button.clicked.connect(self._resume_session)
        recovery_layout.addWidget(self.resume_button)
        self.dismiss_button = QPushButton("Dismiss")
        self.dismiss_button.clicked.connect(self._dismiss_session)
        recovery_layout.addWidget(self.dismiss_button)
        editor_layout.addWidget(self.recovery_banner)
        self.recovery_banner.hide()

        recent_layout = QHBoxLayout()
        recent_label = QLabel("Recent")
        recent_label.setObjectName("mutedLabel")
        recent_layout.addWidget(recent_label)
        self.recent_buttons_layout = recent_layout
        recent_layout.addStretch()
        editor_layout.addLayout(recent_layout)

        header_layout = QHBoxLayout()
        header_layout.setSpacing(10)
        self.note_title_label = QLabel("Today")
        self.note_title_label.setObjectName("noteTitle")
        header_layout.addWidget(self.note_title_label)

        self.note_type_label = QLabel("Global Note")
        self.note_type_label.setObjectName("mutedLabel")
        header_layout.addWidget(self.note_type_label)
        header_layout.addStretch()

        self.time_label = QLabel("Today: 0m")
        self.time_label.setObjectName("timeLabel")
        header_layout.addWidget(self.time_label)

        self.pin_button = QPushButton("Pin")
        self.pin_button.clicked.connect(self._toggle_pin)
        header_layout.addWidget(self.pin_button)

        self.favorite_button = QPushButton("Favorite")
        self.favorite_button.clicked.connect(self._toggle_favorite)
        header_layout.addWidget(self.favorite_button)

        self.color_combo = QComboBox()
        self.color_combo.addItems(COLOR_NAMES)
        self.color_combo.currentTextChanged.connect(self._set_color)
        header_layout.addWidget(self.color_combo)
        editor_layout.addLayout(header_layout)

        self.goal_layout = QHBoxLayout()
        self.goal_label = QLabel("Goal")
        self.goal_label.setObjectName("mutedLabel")
        self.goal_layout.addWidget(self.goal_label)
        self.goal_input = QLineEdit()
        self.goal_input.setPlaceholderText("Goal for this app")
        self.goal_input.editingFinished.connect(self._save_goal)
        self.goal_layout.addWidget(self.goal_input, 1)
        editor_layout.addLayout(self.goal_layout)

        mode_layout = QHBoxLayout()
        self.mode_tabs = QTabBar()
        self.mode_tabs.addTab("Session")
        self.mode_tabs.addTab("Persistent")
        self.mode_tabs.addTab("Info")
        self.mode_tabs.currentChanged.connect(self._on_mode_changed)
        mode_layout.addWidget(self.mode_tabs)
        self.info_section_combo = QComboBox()
        self.info_section_combo.addItems(INFO_SECTIONS.keys())
        self.info_section_combo.currentTextChanged.connect(self._on_info_section_changed)
        self.info_section_combo.hide()
        mode_layout.addWidget(self.info_section_combo)
        mode_layout.addStretch()
        self.checkbox_button = QPushButton("Add checkbox")
        self.checkbox_button.clicked.connect(self._insert_checkbox)
        mode_layout.addWidget(self.checkbox_button)
        self.toggle_checkbox_button = QPushButton("Toggle checkbox")
        self.toggle_checkbox_button.clicked.connect(self._toggle_current_checkbox)
        mode_layout.addWidget(self.toggle_checkbox_button)
        editor_layout.addLayout(mode_layout)

        self.attachments_label = QLabel("Attachments")
        self.attachments_label.setObjectName("mutedLabel")
        editor_layout.addWidget(self.attachments_label)

        self.attachments_list = AttachmentList()
        self.attachments_list.setFixedHeight(136)
        self.attachments_list.itemDoubleClicked.connect(self._open_attachment)
        self.attachments_list.delete_pressed.connect(self._delete_selected_attachment)
        editor_layout.addWidget(self.attachments_list)

        editor_body = QHBoxLayout()
        editor_body.setSpacing(10)
        self.color_strip = QFrame()
        self.color_strip.setFixedWidth(6)
        editor_body.addWidget(self.color_strip)

        self.editor = CheckableTextEdit()
        self.editor.setPlaceholderText("Write notes here...")
        self.editor.setFont(QFont("Segoe UI", 11))
        self.editor.checkbox_toggled.connect(self._on_checkbox_clicked)
        editor_body.addWidget(self.editor, 1)
        editor_layout.addLayout(editor_body, 1)

        body_layout.addWidget(editor_panel, 1)
        root_layout.addLayout(body_layout, 1)
        self.setCentralWidget(central)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.sidebar_tree.viewport():
            if event.type() == QEvent.Type.MouseMove:
                item = self.sidebar_tree.itemAt(event.position().toPoint())
                self._update_sidebar_edit_button(item)
            elif event.type() in {QEvent.Type.Leave, QEvent.Type.Wheel}:
                self._hide_sidebar_edit_button()
        return super().eventFilter(watched, event)

    def _update_sidebar_edit_button(self, item: QTreeWidgetItem | None) -> None:
        if item is None or self._sidebar_item_data(item) is None:
            self._hide_sidebar_edit_button()
            return

        rect = self.sidebar_tree.visualItemRect(item)
        if not rect.isValid():
            self._hide_sidebar_edit_button()
            return

        x = max(4, self.sidebar_tree.viewport().width() - self.sidebar_edit_button.width() - 10)
        y = rect.center().y() - self.sidebar_edit_button.height() // 2
        self.sidebar_edit_item = item
        self.sidebar_edit_button.move(x, y)
        self.sidebar_edit_button.show()
        self.sidebar_edit_button.raise_()

    def _hide_sidebar_edit_button(self) -> None:
        self.sidebar_edit_item = None
        self.sidebar_edit_button.hide()

    def _sidebar_item_data(self, item: QTreeWidgetItem) -> tuple[str, str] | None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return None
        item_type, item_name = data
        if item_type in {"global", "apps", "app_sub", "section", "section_note"}:
            return item_type, item_name
        return None

    def _open_sidebar_context_menu(self, point) -> None:
        item = self.sidebar_tree.itemAt(point)
        if item is None:
            return

        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return

        item_type, item_name = data
        menu = QMenu(self)
        if item_type == "section_root" and item_name == "global":
            menu.addAction("Add Global Note", self._create_global_note)
        elif item_type == "section_root" and item_name == "apps":
            menu.addAction("Add Current App Note", self._add_current_active_app)
        elif item_type == "section":
            menu.addAction(f"Add Note to {item_name}", lambda: self._create_section_note_for_section(item_name))
        elif item_type == "apps":
            menu.addAction(f"Add Sub-Note to {item_name}", lambda: self._create_app_subnote_for_app(item_name))
        else:
            return

        menu.exec(self.sidebar_tree.viewport().mapToGlobal(point))

    def _sync_global_note_order_from_sidebar(self) -> None:
        global_root = None
        for index in range(self.sidebar_tree.topLevelItemCount()):
            candidate = self.sidebar_tree.topLevelItem(index)
            data = candidate.data(0, Qt.ItemDataRole.UserRole)
            if data == ("section_root", "global"):
                global_root = candidate
                break

        if global_root is None:
            self._rebuild_sidebar()
            return

        order = []
        for index in range(global_root.childCount()):
            child = global_root.child(index)
            data = child.data(0, Qt.ItemDataRole.UserRole)
            if data and data[0] == "global":
                order.append(data[1])

        self.store.set_global_note_order(order)
        self._rebuild_sidebar()

    def _load_settings_into_controls(self) -> None:
        settings = self.store.settings()
        self.auto_context_check.blockSignals(True)
        self.global_notes_check.blockSignals(True)
        self.browser_context_check.blockSignals(True)
        self.overlay_check.blockSignals(True)
        self.overlay_opacity_slider.blockSignals(True)
        self.auto_context_check.setChecked(bool(settings.get("auto_context", True)))
        self.global_notes_check.setChecked(bool(settings.get("show_global_notes", True)))
        self.browser_context_check.setChecked(bool(settings.get("browser_url_context", False)))
        self.overlay_check.setChecked(bool(settings.get("overlay_mode", False)))
        opacity = int(float(settings.get("overlay_opacity", 0.94)) * 100)
        self.overlay_opacity_slider.setValue(max(60, min(100, opacity)))
        self.overlay_opacity_label.setText(f"{self.overlay_opacity_slider.value()}%")
        self.auto_context_check.blockSignals(False)
        self.global_notes_check.blockSignals(False)
        self.browser_context_check.blockSignals(False)
        self.overlay_check.blockSignals(False)
        self.overlay_opacity_slider.blockSignals(False)
        if self.overlay_check.isChecked():
            self._apply_overlay(True)

    def _poll_active_app(self) -> None:
        if self.browser_context_check.isChecked():
            detected = self.detector.active_browser_context_name() or "Unknown App"
        else:
            detected = self.detector.active_app_name() or "Unknown App"

        if detected != self.current_detected_app:
            self.current_detected_app = detected
            self.current_app_label.setText(f"Active: {detected}")
            self._handle_app_context_changed()

        if self.auto_context_check.isChecked():
            self._switch_to_app_note(self.current_detected_app)

    def _rebuild_sidebar(self) -> None:
        self.sidebar_tree.blockSignals(True)
        self._hide_sidebar_edit_button()
        self.sidebar_tree.clear()
        self.sidebar_items.clear()

        if self.store.settings().get("show_global_notes", True):
            global_root = self._section_item("Global Notes")
            global_root.setData(0, Qt.ItemDataRole.UserRole, ("section_root", "global"))
            global_root.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled)
            self.sidebar_tree.addTopLevelItem(global_root)
            for note_name in self.store.global_notes():
                item = self._note_item("global", note_name)
                global_root.addChild(item)
            global_root.setExpanded(True)

        app_root = self._section_item("App Notes")
        app_root.setData(0, Qt.ItemDataRole.UserRole, ("section_root", "apps"))
        app_root.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.sidebar_tree.addTopLevelItem(app_root)
        app_notes = self._visible_app_notes()
        if not app_notes:
            app_root.addChild(self._empty_item("None"))
        for note_name in app_notes:
            app_item = self._note_item("apps", note_name)
            app_root.addChild(app_item)
            for subnote_name in self.store.app_subnotes(note_name):
                sub_ref = self.store.encode_subnote_name(note_name, subnote_name)
                sub_item = self._note_item("app_sub", sub_ref)
                app_item.addChild(sub_item)
            app_item.setExpanded(True)
        app_root.setExpanded(True)

        for section_name in self.store.custom_sections():
            section_item = self._custom_section_item(section_name)
            self.sidebar_tree.addTopLevelItem(section_item)
            section_notes = self.store.section_notes(section_name)
            if not section_notes:
                section_item.addChild(self._empty_item("None"))
            for note_name in section_notes:
                note_ref = self.store.encode_section_note_name(section_name, note_name)
                section_item.addChild(self._note_item("section_note", note_ref))
            section_item.setExpanded(True)

        selected_item = self.sidebar_items.get((self.current_note_type, self.current_note_name))
        if selected_item is not None:
            self.sidebar_tree.setCurrentItem(selected_item)

        self.sidebar_tree.blockSignals(False)
        self._rebuild_recents()

    def _visible_app_notes(self) -> list[str]:
        active_app = self.current_detected_app.strip() or "Unknown App"
        if self.store.note_exists("apps", active_app):
            return [active_app]
        return []

    def _current_note_app_name(self) -> str:
        if self.current_note_type == "apps":
            return self.current_note_name
        if self.current_note_type == "app_sub":
            app_name, _ = self.store.decode_subnote_name(self.current_note_name)
            return app_name
        return ""

    def _handle_app_context_changed(self) -> None:
        current_app_note = self._current_note_app_name()
        if current_app_note and current_app_note != self.current_detected_app:
            self.current_note_type = ""
            self.current_note_name = ""
            self._rebuild_sidebar()
            self._select_initial_note()
            return
        self._rebuild_sidebar()

    def _section_item(self, title: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem([title])
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        return item

    def _custom_section_item(self, title: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem([title])
        item.setData(0, Qt.ItemDataRole.UserRole, ("section", title))
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDropEnabled)
        return item

    def _empty_item(self, title: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem([title])
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        return item

    def _note_item(self, note_type: str, note_name: str) -> QTreeWidgetItem:
        note = self.store.get_note(note_type, note_name)
        prefixes = []
        if note.get("favorite") and note_type == "apps":
            prefixes.append("Fav")
        if note.get("pinned"):
            prefixes.append("Pinned")
        label_prefix = f"[{', '.join(prefixes)}] " if prefixes else ""
        if note_type == "app_sub":
            _, display_name = self.store.decode_subnote_name(note_name)
        elif note_type == "section_note":
            _, display_name = self.store.decode_section_note_name(note_name)
        else:
            display_name = note_name
        item = QTreeWidgetItem([f"{label_prefix}{display_name}"])
        item.setData(0, Qt.ItemDataRole.UserRole, (note_type, note_name))
        if note_type == "global":
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsDragEnabled)
        self.sidebar_items[(note_type, note_name)] = item
        return item

    def _rebuild_recents(self) -> None:
        for button in self.recent_buttons:
            self.recent_buttons_layout.removeWidget(button)
            button.deleteLater()
        self.recent_buttons.clear()

        for recent in self._visible_recent_notes():
            button = QPushButton(self.store.display_name(recent["type"], recent["name"]))
            button.setProperty("note_type", recent["type"])
            button.setProperty("note_name", recent["name"])
            button.clicked.connect(self._select_recent)
            self.recent_buttons_layout.insertWidget(len(self.recent_buttons) + 1, button)
            self.recent_buttons.append(button)

    def _visible_recent_notes(self) -> list[dict[str, str]]:
        visible = []
        for recent in self.store.recent_notes():
            note_type = recent["type"]
            name = recent["name"]
            if note_type == "apps" and name != self.current_detected_app:
                continue
            if note_type == "app_sub":
                app_name, _ = self.store.decode_subnote_name(name)
                if app_name != self.current_detected_app:
                    continue
            visible.append(recent)
        return visible

    def _select_recent(self) -> None:
        button = self.sender()
        if not isinstance(button, QPushButton):
            return
        if self.auto_context_check.isChecked():
            self.auto_context_check.setChecked(False)
        self._select_note(str(button.property("note_type")), str(button.property("note_name")))

    def _on_sidebar_item_clicked(self, item: QTreeWidgetItem) -> None:
        note_data = item.data(0, Qt.ItemDataRole.UserRole)
        if not note_data:
            return
        if note_data[0] in {"section", "section_root"}:
            item.setExpanded(not item.isExpanded())
            return
        if self.auto_context_check.isChecked():
            self.auto_context_check.setChecked(False)
        note_type, note_name = note_data
        self._select_note(note_type, note_name)

    def _edit_hovered_sidebar_item(self) -> None:
        if self.sidebar_edit_item is None:
            return
        item_data = self._sidebar_item_data(self.sidebar_edit_item)
        if item_data is None:
            return
        item_type, item_name = item_data
        self._hide_sidebar_edit_button()
        if item_type == "section":
            self._rename_section(item_name)
        else:
            self._rename_note(item_type, item_name)

    def _open_add_dialog(self) -> None:
        dialog = AddDialog(self.current_detected_app or "Unknown App", self)
        dialog.add_current_app_requested.connect(self._add_current_active_app)
        dialog.add_open_app_requested.connect(self._open_app_picker)
        dialog.add_global_requested.connect(self._create_global_note)
        dialog.add_subnote_requested.connect(self._create_app_subnote)
        dialog.add_section_requested.connect(self._create_custom_section)
        dialog.add_section_note_requested.connect(self._create_section_note)
        dialog.add_music_requested.connect(self._add_music_attachment)
        dialog.add_media_requested.connect(self._add_media_attachment)
        dialog.exec()

    def _add_current_active_app(self) -> None:
        app_name = self.current_detected_app or self.detector.active_app_name() or "Unknown App"
        self._add_app_note(app_name)

    def _open_app_picker(self) -> None:
        app_names = sorted(set(self.detector.available_app_names(include_common=False)), key=str.casefold)
        if not app_names:
            self._show_error("No open app windows were found.")
            return
        dialog = AppPickerDialog(app_names, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        app_name = dialog.selected_app_name()
        if not app_name:
            return

        self._add_app_note(app_name)

    def _add_app_note(self, app_name: str) -> None:
        is_current_context = app_name == self.current_detected_app
        if is_current_context and self.auto_context_check.isChecked():
            self.auto_context_check.setChecked(False)
        created = self.store.ensure_app_note(app_name)
        if created:
            self.store.add_timeline_event("created", "apps", app_name)
        self._rebuild_sidebar()
        if is_current_context:
            self._select_note("apps", app_name)

    def _create_global_note(self) -> None:
        name, accepted = QInputDialog.getText(self, "New Global Note", "Global note name:")
        if not accepted:
            return

        try:
            note_name = self.store.create_global_note(name)
        except ValueError as error:
            self._show_error(str(error))
            return

        if self.auto_context_check.isChecked():
            self.auto_context_check.setChecked(False)
        self.store.add_timeline_event("created", "global", note_name)
        self._rebuild_sidebar()
        self._select_note("global", note_name)

    def _create_app_subnote(self) -> None:
        app_name = self._current_app_context_name()
        self._create_app_subnote_for_app(app_name)

    def _create_app_subnote_for_app(self, app_name: str) -> None:
        self.store.ensure_app_note(app_name)

        name, accepted = QInputDialog.getText(
            self,
            "New App Sub-Note",
            f"Sub-note name for {app_name}:",
        )
        if not accepted:
            return

        try:
            sub_ref = self.store.create_app_subnote(app_name, name)
        except ValueError as error:
            self._show_error(str(error))
            return

        if self.auto_context_check.isChecked():
            self.auto_context_check.setChecked(False)
        self.store.add_timeline_event("created", "app_sub", sub_ref, app_name)
        self._rebuild_sidebar()
        if app_name == self.current_detected_app:
            self._select_note("app_sub", sub_ref)

    def _create_custom_section(self) -> None:
        name, accepted = QInputDialog.getText(self, "New Section", "Section name:")
        if not accepted:
            return

        try:
            section_name = self.store.create_section(name)
        except ValueError as error:
            self._show_error(str(error))
            return

        self.store.add_timeline_event("created", "section", section_name, "section")
        self._rebuild_sidebar()

    def _create_section_note(self) -> None:
        section_name = self._current_section_context_name()
        if not section_name:
            section_name, accepted = QInputDialog.getText(self, "Section", "Section name:")
            if not accepted:
                return
        self._create_section_note_for_section(section_name)

    def _create_section_note_for_section(self, section_name: str) -> None:
        name, accepted = QInputDialog.getText(
            self,
            "New Section Note",
            f"Note name for {section_name}:",
        )
        if not accepted:
            return

        try:
            note_ref = self.store.create_section_note(section_name, name)
        except ValueError as error:
            self._show_error(str(error))
            return

        if self.auto_context_check.isChecked():
            self.auto_context_check.setChecked(False)
        self.store.add_timeline_event("created", "section_note", note_ref, section_name)
        self._rebuild_sidebar()
        self._select_note("section_note", note_ref)

    def _add_music_attachment(self) -> None:
        self._add_attachments(
            "music",
            "Music Files (*.mp3 *.wav *.flac *.ogg *.m4a *.aac);;All Files (*)",
        )

    def _add_media_attachment(self) -> None:
        self._add_attachments(
            "media",
            "Media Files (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.mp4 *.mov *.avi *.mkv *.webm);;All Files (*)",
        )

    def _add_attachments(self, attachment_type: str, file_filter: str) -> None:
        if not self.current_note_type or not self.current_note_name or self.current_mode == "info":
            self._show_error("Select a note before adding attachments.")
            return

        paths, _ = QFileDialog.getOpenFileNames(
            self,
            f"Add {attachment_type.title()}",
            "",
            file_filter,
        )
        if not paths:
            return

        added = 0
        for path in paths:
            try:
                self.store.add_attachment(self.current_note_type, self.current_note_name, path, attachment_type)
                added += 1
            except OSError as error:
                self._show_error(f"Could not attach {path}: {error}")

        if added:
            self.store.add_timeline_event(
                "attachment_added",
                self.current_note_type,
                self.current_note_name,
                f"{added} {attachment_type}",
            )
            self._refresh_attachments()

    def _open_attachment(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _delete_selected_attachment(self) -> None:
        item = self.attachments_list.currentItem()
        if item is None:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self._delete_attachment(str(path))

    def _delete_attachment(self, path: str) -> None:
        if not self.current_note_type or not self.current_note_name:
            return

        attachment_name = Path(path).name
        confirmed = QMessageBox.question(
            self,
            "Delete Attachment",
            f"Remove '{attachment_name}' from this note?",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if confirmed != QMessageBox.StandardButton.Yes:
            return

        if self.store.remove_attachment(self.current_note_type, self.current_note_name, path):
            self.store.add_timeline_event(
                "attachment_deleted",
                self.current_note_type,
                self.current_note_name,
                attachment_name,
            )
            self._refresh_attachments()

    def _rename_note(self, note_type: str, note_name: str) -> None:
        if note_type == "app_sub":
            _, current_display_name = self.store.decode_subnote_name(note_name)
        elif note_type == "section_note":
            _, current_display_name = self.store.decode_section_note_name(note_name)
        else:
            current_display_name = note_name

        new_name, accepted = QInputDialog.getText(
            self,
            "Rename or Delete",
            "New name. Leave empty to delete:",
            text=current_display_name,
        )
        if not accepted:
            return

        if not new_name.strip():
            self._delete_note(note_type, note_name)
            return

        try:
            new_ref = self.store.rename_note(note_type, note_name, new_name)
        except ValueError as error:
            self._show_error(str(error))
            return

        self.store.add_timeline_event("renamed", note_type, new_ref, self.store.display_name(note_type, note_name))
        self._rebuild_sidebar()
        self._select_note(note_type, new_ref)

    def _rename_section(self, section_name: str) -> None:
        new_name, accepted = QInputDialog.getText(
            self,
            "Rename or Delete Section",
            "New section name. Leave empty to delete:",
            text=section_name,
        )
        if not accepted:
            return

        if not new_name.strip():
            self._delete_section(section_name)
            return

        try:
            renamed = self.store.rename_section(section_name, new_name)
        except ValueError as error:
            self._show_error(str(error))
            return

        self.store.add_timeline_event("renamed", "section", renamed, section_name)
        self._rebuild_sidebar()

    def _rename_current_note(self) -> None:
        if self.current_note_type and self.current_note_name:
            self._rename_note(self.current_note_type, self.current_note_name)

    def _open_bulk_delete_dialog(self) -> None:
        notes = self._bulk_delete_notes()
        if not notes:
            self._show_error("There are no notes to delete.")
            return

        dialog = BulkDeleteDialog(notes, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        selected = dialog.selected_notes()
        if not selected:
            return

        confirmed = QMessageBox.question(
            self,
            "Bulk Delete",
            f"Delete {len(selected)} selected note{'s' if len(selected) != 1 else ''}? This cannot be undone.",
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if confirmed != QMessageBox.StandardButton.Yes:
            return

        current_deleted = any(self._is_current_or_child(note_type, note_name) for note_type, note_name in selected)
        for note_type, note_name in selected:
            if self.store.note_exists(note_type, note_name):
                self.store.delete_note(note_type, note_name)
                self.store.add_timeline_event("deleted", note_type, note_name, "bulk")

        if current_deleted:
            self.current_note_type = ""
            self.current_note_name = ""
            self._rebuild_sidebar()
            self._select_initial_note()
        else:
            self._rebuild_sidebar()

    def _bulk_delete_notes(self) -> list[tuple[str, str, str]]:
        notes: list[tuple[str, str, str]] = []
        for note_name in self.store.global_notes():
            notes.append(("global", note_name, f"Global - {note_name}"))
        for app_name in self.store.app_notes():
            notes.append(("apps", app_name, f"App - {app_name}"))
            for subnote_name in self.store.app_subnotes(app_name):
                sub_ref = self.store.encode_subnote_name(app_name, subnote_name)
                notes.append(("app_sub", sub_ref, f"Sub - {app_name} / {subnote_name}"))
        for section_name in self.store.custom_sections():
            for note_name in self.store.section_notes(section_name):
                note_ref = self.store.encode_section_note_name(section_name, note_name)
                notes.append(("section_note", note_ref, f"{section_name} - {note_name}"))
        return notes

    def _delete_note(self, note_type: str, note_name: str) -> None:
        display_name = self.store.display_name(note_type, note_name)
        if note_type == "apps":
            message = f"Delete '{display_name}' and all of its sub-notes?"
        else:
            message = f"Delete '{display_name}'?"

        confirmed = QMessageBox.question(
            self,
            "Delete Note",
            message,
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if confirmed != QMessageBox.StandardButton.Yes:
            return

        was_current = self._is_current_or_child(note_type, note_name)
        self.store.delete_note(note_type, note_name)
        self.store.add_timeline_event("deleted", note_type, note_name)

        if was_current:
            self.current_note_type = ""
            self.current_note_name = ""
            self._rebuild_sidebar()
            self._select_initial_note()
        else:
            self._rebuild_sidebar()

    def _delete_current_note(self) -> None:
        if self.current_note_type and self.current_note_name:
            self._delete_note(self.current_note_type, self.current_note_name)

    def _delete_section(self, section_name: str) -> None:
        message = f"Delete section '{section_name}' and all notes inside it?"
        confirmed = QMessageBox.question(
            self,
            "Delete Section",
            message,
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
            QMessageBox.StandardButton.Cancel,
        )
        if confirmed != QMessageBox.StandardButton.Yes:
            return

        was_current = False
        if self.current_note_type == "section_note":
            current_section, _ = self.store.decode_section_note_name(self.current_note_name)
            was_current = current_section == section_name

        self.store.delete_section(section_name)
        self.store.add_timeline_event("deleted", "section", section_name)
        if was_current:
            self.current_note_type = ""
            self.current_note_name = ""
            self._rebuild_sidebar()
            self._select_initial_note()
        else:
            self._rebuild_sidebar()

    def _is_current_or_child(self, note_type: str, note_name: str) -> bool:
        if self.current_note_type == note_type and self.current_note_name == note_name:
            return True
        if note_type == "apps" and self.current_note_type == "app_sub":
            app_name, _ = self.store.decode_subnote_name(self.current_note_name)
            return app_name == note_name
        return False

    def _current_app_context_name(self) -> str:
        if self.current_note_type == "apps":
            return self.current_note_name
        if self.current_note_type == "app_sub":
            app_name, _ = self.store.decode_subnote_name(self.current_note_name)
            return app_name
        return self.current_detected_app or "Unknown App"

    def _current_section_context_name(self) -> str:
        if self.current_note_type == "section_note":
            section_name, _ = self.store.decode_section_note_name(self.current_note_name)
            return section_name
        sections = self.store.custom_sections()
        return sections[0] if sections else ""

    def _show_error(self, message: str) -> None:
        QMessageBox.warning(self, "ContextPad", message)

    def _overlay_hotkey_sequence(self) -> str:
        settings = self.store.settings()
        return str(settings.get("overlay_hotkey") or settings.get("quick_capture_hotkey") or "Ctrl+Alt+Space")

    def _on_auto_context_toggled(self, checked: bool) -> None:
        self.store.set_setting("auto_context", checked)
        if checked:
            self._switch_to_app_note(self.current_detected_app)

    def _on_global_notes_toggled(self, checked: bool) -> None:
        self.store.set_setting("show_global_notes", checked)
        if not checked and self.current_note_type == "global":
            if not self._switch_to_app_note(self.current_detected_app):
                self._select_first_app_note()
        self._rebuild_sidebar()

    def _on_browser_context_toggled(self, checked: bool) -> None:
        self.store.set_setting("browser_url_context", checked)

    def _on_overlay_toggled(self, checked: bool) -> None:
        self.store.set_setting("overlay_mode", checked)
        self._apply_overlay(checked)

    def _on_overlay_opacity_changed(self, value: int) -> None:
        self.overlay_opacity_label.setText(f"{value}%")
        self.store.set_setting("overlay_opacity", value / 100)
        if self.overlay_window is not None and self.overlay_window.isVisible():
            self.overlay_window.setWindowOpacity(value / 100)

    def _apply_overlay(self, enabled: bool) -> None:
        if enabled:
            self._show_overlay_panel()
        else:
            if self.overlay_window is not None:
                self.overlay_window.hide()

    def _show_overlay_from_hotkey(self) -> None:
        if self.overlay_window is not None and self.overlay_window.isVisible():
            self.overlay_check.setChecked(False)
            return
        if not self.overlay_check.isChecked():
            self.overlay_check.setChecked(True)
        else:
            self._apply_overlay(True)

    def _show_overlay_panel(self) -> None:
        self.editor_controller.save_now()
        if self.overlay_window is None:
            self.overlay_window = OverlayWindow(self.store)

        opacity = float(self.store.settings().get("overlay_opacity", 0.94))
        note_type = self.current_note_type if self.current_mode != "info" else ""
        note_name = self.current_note_name if self.current_mode != "info" else ""
        self.overlay_window.show_note(note_type, note_name, self.current_mode, opacity)
        if sys.platform != "win32":
            return

        try:
            hwnd = int(self.overlay_window.winId())
            user32 = ctypes.windll.user32
            SW_RESTORE = 9
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
            user32.BringWindowToTop(hwnd)
        except Exception:
            pass

    def _switch_to_app_note(self, app_name: str) -> bool:
        clean_name = app_name.strip() or "Unknown App"
        if not self.store.note_exists("apps", clean_name):
            return False
        if self.current_note_type == "apps" and self.current_note_name == clean_name:
            return True
        self._select_note("apps", clean_name)
        return True

    def _select_initial_note(self) -> None:
        if self.store.settings().get("show_global_notes", True) and self._select_first_global_note():
            return
        if self._select_first_app_note():
            return
        if self._select_first_section_note():
            return
        fallback = self.store.create_global_note("Today") if not self.store.note_exists("global", "Today") else "Today"
        self._select_note("global", fallback)

    def _select_first_global_note(self) -> bool:
        global_notes = self.store.global_notes()
        if not global_notes:
            return False
        self._select_note("global", global_notes[0])
        return True

    def _select_first_app_note(self) -> bool:
        app_notes = self._visible_app_notes()
        if not app_notes:
            return False
        self._select_note("apps", app_notes[0])
        return True

    def _select_first_section_note(self) -> bool:
        for section_name in self.store.custom_sections():
            notes = self.store.section_notes(section_name)
            if notes:
                self._select_note("section_note", self.store.encode_section_note_name(section_name, notes[0]))
                return True
        return False

    def _select_note(self, note_type: str, note_name: str) -> None:
        if not self.store.note_exists(note_type, note_name):
            return
        if not self._note_allowed_in_current_context(note_type, note_name):
            return

        self._commit_work_time()
        self.current_note_type = note_type
        self.current_note_name = note_name
        if self.current_mode == "info":
            self._show_info_content()
        else:
            self.editor_controller.load_note(note_type, note_name, self.current_mode)
        self.store.add_recent(note_type, note_name)
        self.store.add_timeline_event("opened", note_type, note_name, self.current_mode)
        self.work_started_at = time.monotonic()

        readable_type = {
            "global": "Global Note",
            "apps": "App Note",
            "app_sub": "App Sub-Note",
            "section_note": "Section Note",
        }.get(note_type, "Note")
        self.note_title_label.setText(self.store.display_name(note_type, note_name))
        self.note_type_label.setText(f"{readable_type} - {self.current_mode.title()}")

        selected_item = self.sidebar_items.get((note_type, note_name))
        if selected_item is not None:
            self.sidebar_tree.setCurrentItem(selected_item)

        self._refresh_note_controls()
        self._show_recovery_if_needed()
        self._rebuild_recents()

    def _note_allowed_in_current_context(self, note_type: str, note_name: str) -> bool:
        if note_type == "apps":
            return note_name == self.current_detected_app
        if note_type == "app_sub":
            app_name, _ = self.store.decode_subnote_name(note_name)
            return app_name == self.current_detected_app
        return True

    def _readable_note_type(self) -> str:
        return {
            "global": "Global Note",
            "apps": "App Note",
            "app_sub": "App Sub-Note",
            "section_note": "Section Note",
        }.get(self.current_note_type, "Note")

    def _refresh_note_controls(self) -> None:
        if not self.current_note_type or not self.current_note_name:
            return
        note = self.store.get_note(self.current_note_type, self.current_note_name)

        pinned = bool(note.get("pinned"))
        favorite = bool(note.get("favorite"))
        self.pin_button.setText("Unpin" if pinned else "Pin")
        self.favorite_button.setText("Unfavorite" if favorite else "Favorite")
        self.pin_button.setProperty("active", "true" if pinned else "false")
        self.favorite_button.setProperty("active", "true" if favorite else "false")
        self.pin_button.style().unpolish(self.pin_button)
        self.pin_button.style().polish(self.pin_button)
        self.favorite_button.style().unpolish(self.favorite_button)
        self.favorite_button.style().polish(self.favorite_button)

        self.favorite_button.setEnabled(self.current_note_type == "apps")
        self.goal_label.setVisible(self.current_note_type in {"apps", "app_sub"})
        self.goal_input.setVisible(self.current_note_type in {"apps", "app_sub"})

        self.goal_input.blockSignals(True)
        self.goal_input.setText(str(note.get("goal", "")))
        self.goal_input.blockSignals(False)

        color = str(note.get("color", "Blue"))
        self.color_combo.blockSignals(True)
        self.color_combo.setCurrentText(color)
        self.color_combo.blockSignals(False)
        self.color_strip.setStyleSheet(f"background: {COLOR_HEX.get(color, COLOR_HEX['Blue'])}; border-radius: 3px;")
        editing_enabled = self.current_mode != "info"
        self.checkbox_button.setEnabled(editing_enabled)
        self.toggle_checkbox_button.setEnabled(editing_enabled)
        self.pin_button.setEnabled(editing_enabled)
        self.favorite_button.setEnabled(editing_enabled and self.current_note_type == "apps")
        self.color_combo.setEnabled(editing_enabled)
        self.goal_input.setEnabled(editing_enabled)
        self._refresh_attachments()
        self._update_time_label()

    def _refresh_attachments(self) -> None:
        if self.current_mode == "info" or not self.current_note_type or not self.current_note_name:
            self.attachments_label.hide()
            self.attachments_list.hide()
            return

        attachments = self.store.note_attachments(self.current_note_type, self.current_note_name)
        self.attachments_list.clear()
        for attachment in attachments:
            label = f"{attachment.get('type', 'file').title()}: {attachment.get('name', '')}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, attachment.get("path", ""))
            item.setSizeHint(QSize(0, 68))
            self.attachments_list.addItem(item)
            row = AttachmentRow(attachment)
            row.delete_requested.connect(self._delete_attachment)
            self.attachments_list.setItemWidget(item, row)

        has_attachments = bool(attachments)
        self.attachments_label.setVisible(has_attachments)
        self.attachments_list.setVisible(has_attachments)

    def _on_mode_changed(self, index: int) -> None:
        mode = ("session", "persistent", "info")[index]
        if mode == self.current_mode:
            return
        if self.current_mode != "info":
            self.last_note_mode = self.current_mode
        self.current_mode = mode
        if self.current_note_type and self.current_note_name:
            if mode == "info":
                self.editor_controller.save_now()
                self.info_section_combo.show()
                self._show_info_content()
            else:
                self.info_section_combo.hide()
                self.editor.setReadOnly(False)
                self.editor_controller.load_note(self.current_note_type, self.current_note_name, self.current_mode)
                self.note_type_label.setText(
                    f"{self._readable_note_type()} - {self.current_mode.title()}"
                )
            self._show_recovery_if_needed()
            self._refresh_note_controls()

    def _show_info_content(self) -> None:
        self.editor_controller.save_now()
        section_name = self.info_section_combo.currentText() or next(iter(INFO_SECTIONS))
        self.editor.blockSignals(True)
        self.editor.setPlainText(INFO_SECTIONS.get(section_name, INFO_TEXT))
        self.editor.moveCursor(QTextCursor.MoveOperation.Start)
        self.editor.blockSignals(False)
        self.editor.setReadOnly(True)
        self.note_type_label.setText(f"Guide: {section_name} - Read Only")
        self.save_status_label.setText("Info")
        self.attachments_label.hide()
        self.attachments_list.hide()

    def _on_info_section_changed(self, *_: object) -> None:
        if self.current_mode == "info":
            self._show_info_content()

    def _toggle_pin(self) -> None:
        note = self.store.get_note(self.current_note_type, self.current_note_name)
        pinned = not note.get("pinned")
        self.store.set_note_meta(self.current_note_type, self.current_note_name, "pinned", pinned)
        self.store.add_timeline_event("pinned" if pinned else "unpinned", self.current_note_type, self.current_note_name)
        self._refresh_note_controls()
        self._rebuild_sidebar()

    def _toggle_favorite(self) -> None:
        if self.current_note_type != "apps":
            return
        note = self.store.get_note(self.current_note_type, self.current_note_name)
        favorite = not note.get("favorite")
        self.store.set_note_meta("apps", self.current_note_name, "favorite", favorite)
        self.store.add_timeline_event("favorited" if favorite else "unfavorited", "apps", self.current_note_name)
        self._refresh_note_controls()
        self._rebuild_sidebar()

    def _set_color(self, color: str) -> None:
        if not self.current_note_type or not self.current_note_name:
            return
        self.store.set_note_meta(self.current_note_type, self.current_note_name, "color", color)
        self.store.add_timeline_event("color_changed", self.current_note_type, self.current_note_name, color)
        self._refresh_note_controls()

    def _save_goal(self) -> None:
        if self.current_note_type not in {"apps", "app_sub"}:
            return
        goal = self.goal_input.text().strip()
        self.store.set_note_meta(self.current_note_type, self.current_note_name, "goal", goal)
        self.store.add_timeline_event("goal_updated", self.current_note_type, self.current_note_name, goal[:80])

    def _insert_checkbox(self) -> None:
        if self.current_mode == "info":
            return
        self.editor.insert_checkbox()
        self.store.add_timeline_event("checkbox_added", self.current_note_type, self.current_note_name, self.current_mode)

    def _toggle_current_checkbox(self) -> None:
        if self.current_mode == "info":
            return
        if self.editor.toggle_current_checkbox():
            self.store.add_timeline_event("checkbox_toggled", self.current_note_type, self.current_note_name, self.current_mode)
        self.editor.setFocus()

    def _on_checkbox_clicked(self) -> None:
        if self.current_mode != "info" and self.current_note_type and self.current_note_name:
            self.store.add_timeline_event("checkbox_toggled", self.current_note_type, self.current_note_name, self.current_mode)

    def _show_recovery_if_needed(self) -> None:
        if not self.current_note_type or not self.current_note_name or self.current_mode != "session":
            self.recovery_banner.hide()
            return
        if not self.store.has_recoverable_session(self.current_note_type, self.current_note_name):
            self.recovery_banner.hide()
            return
        unfinished = self.store.unfinished_session_tasks(self.current_note_type, self.current_note_name)
        self.recovery_label.setText(f"Last Session: {unfinished} unfinished tasks found.")
        self.recovery_banner.show()

    def _resume_session(self) -> None:
        self.store.resume_recovery(self.current_note_type, self.current_note_name)
        self.recovery_banner.hide()
        self.editor_controller.load_note(self.current_note_type, self.current_note_name, "session")

    def _dismiss_session(self) -> None:
        self.store.dismiss_recovery(self.current_note_type, self.current_note_name)
        self.recovery_banner.hide()

    def _open_timeline(self) -> None:
        self._commit_work_time()
        TimelineDialog(self.store, self).exec()

    def _open_hotkey_settings(self) -> None:
        overlay_was_visible = self.overlay_window is not None and self.overlay_window.isVisible()
        if overlay_was_visible:
            self.overlay_window.hide()

        dialog = HotkeySettingsDialog(self._overlay_hotkey_sequence(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            if overlay_was_visible and self.overlay_check.isChecked():
                self._apply_overlay(True)
            return

        sequence = dialog.selected_sequence()
        if GlobalHotkey._parse_sequence(sequence) is None:
            self._show_error("Use a supported shortcut like Ctrl+Alt+Space, Ctrl+Shift+K, or Alt+F8.")
            if overlay_was_visible and self.overlay_check.isChecked():
                self._apply_overlay(True)
            return

        self.store.set_setting("overlay_hotkey", sequence)
        if not self.hotkey.register(sequence):
            self._show_error(f"Windows could not register {sequence}. It may already be used by another app.")
        else:
            self.hotkey_button.setToolTip(f"Overlay: {sequence}")
        if overlay_was_visible and self.overlay_check.isChecked():
            self._apply_overlay(True)

    def _on_hotkey_registration_changed(self, registered: bool, message: str) -> None:
        self.hotkey_button.setText("Hotkey" if registered else "Hotkey !")
        self.hotkey_button.setToolTip(f"Overlay: {message}")

    def _after_note_saved(self) -> None:
        self._show_recovery_if_needed()
        self._update_time_label()

    def _commit_work_time(self) -> None:
        if not self.current_note_type or not self.current_note_name:
            self.work_started_at = time.monotonic()
            return
        now = time.monotonic()
        seconds = int(now - self.work_started_at)
        if seconds > 0:
            self.store.add_work_seconds(self.current_note_type, self.current_note_name, seconds)
            self.work_started_at = now
            self._update_time_label()

    def _update_time_label(self) -> None:
        if not self.current_note_type or not self.current_note_name:
            self.time_label.setText("Today: 0m")
            return
        seconds = self.store.work_seconds_today(self.current_note_type, self.current_note_name)
        minutes = max(0, seconds // 60)
        if minutes < 60:
            self.time_label.setText(f"Today: {minutes}m")
        else:
            hours = minutes // 60
            rest = minutes % 60
            self.time_label.setText(f"Today: {hours}h {rest}m")

    def closeEvent(self, event: QCloseEvent) -> None:
        self.editor_controller.save_now()
        if self.overlay_window is not None:
            self.overlay_window.save_now()
            self.overlay_window.close()
        self._commit_work_time()
        self.hotkey.unregister()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_NAME)
    app.setStyleSheet(APP_STYLE)

    window = MainWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

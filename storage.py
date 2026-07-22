from __future__ import annotations

import json
import os
import re
import shutil
import time
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path
from typing import Any


DEFAULT_GLOBAL_NOTES = ("Today", "Ideas", "Urgent")
COLOR_NAMES = ("Slate", "Blue", "Green", "Amber", "Rose", "Violet")
NOISY_APP_NOTE_NAMES = {
    "contextpad",
    "new notification",
    "ptoytrayiconwindow",
    "search",
    "system tray overflow window",
    "system tray overflow window.",
    "task switching",
    "unknown app",
}
CHECKBOX_OPEN_RE = re.compile(r"^\s*(?:[-*]\s+\[\s\]\s+|☐\s+)", re.MULTILINE)
CHECKBOX_DONE_RE = re.compile(r"^\s*(?:[-*]\s+\[[xX]\]\s+|☑\s+)", re.MULTILINE)


def default_note() -> dict[str, Any]:
    return {
        "content": "",
        "persistent_content": "",
        "session_content": "",
        "session_date": today_key(),
        "updated_at": "",
        "pinned": False,
        "favorite": False,
        "color": "Blue",
        "goal": "",
        "attachments": [],
    }


def default_app_note() -> dict[str, Any]:
    note = default_note()
    note["subnotes"] = {}
    note["manual"] = True
    return note


def default_data() -> dict[str, Any]:
    return {
        "settings": {
            "show_global_notes": True,
            "auto_context": True,
            "overlay_mode": False,
            "overlay_opacity": 0.94,
            "overlay_hotkey": "Ctrl+Alt+Space",
            "browser_url_context": False,
            "quick_capture_hotkey": "Ctrl+Alt+Space",
            "dismissed_sessions": {},
            "recent_notes": [],
            "global_note_order": list(DEFAULT_GLOBAL_NOTES),
            "deleted_default_global_notes": [],
        },
        "global": {
            name: default_note()
            for name in DEFAULT_GLOBAL_NOTES
        },
        "apps": {},
        "sections": {},
        "timeline": [],
        "working_time": {},
    }


def today_key() -> str:
    return date.today().isoformat()


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def default_notes_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "ContextPad" / "notes.json"
    return Path.home() / "AppData" / "Local" / "ContextPad" / "notes.json"


def legacy_notes_path() -> Path:
    return Path(__file__).resolve().parent / "notes.json"


class NoteStore:
    """JSON-backed persistence for notes, metadata, timeline, and timers."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_notes_path()
        if path is None:
            self._migrate_legacy_notes()
        self.data = self._load()
        self._normalize()
        self.save()

    def _migrate_legacy_notes(self) -> None:
        old_path = legacy_notes_path()
        if self.path.exists() or not old_path.exists() or old_path == self.path:
            return

        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(old_path.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError:
            pass

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return default_data()

        try:
            with self.path.open("r", encoding="utf-8") as file:
                loaded = json.load(file)
        except (json.JSONDecodeError, OSError):
            backup = self.path.with_suffix(".corrupt.json")
            try:
                self.path.replace(backup)
            except OSError:
                pass
            return default_data()

        return loaded if isinstance(loaded, dict) else default_data()

    def _normalize(self) -> None:
        defaults = default_data()

        if not isinstance(self.data.get("settings"), dict):
            self.data["settings"] = {}
        for key, value in defaults["settings"].items():
            self.data["settings"].setdefault(key, deepcopy(value))

        if not isinstance(self.data.get("global"), dict):
            self.data["global"] = {}
        deleted_defaults = set(self.data["settings"].get("deleted_default_global_notes", []))
        for name in DEFAULT_GLOBAL_NOTES:
            if name not in deleted_defaults:
                self.data["global"].setdefault(name, default_note())

        if not isinstance(self.data.get("apps"), dict):
            self.data["apps"] = {}
        if not isinstance(self.data.get("sections"), dict):
            self.data["sections"] = {}
        if not isinstance(self.data.get("timeline"), list):
            self.data["timeline"] = []
        if not isinstance(self.data.get("working_time"), dict):
            self.data["working_time"] = {}

        for bucket in ("global", "apps"):
            for note_name, note in list(self.data[bucket].items()):
                self.data[bucket][note_name] = self._normalize_note(note)
                if bucket == "apps":
                    subnotes = self.data[bucket][note_name].get("subnotes", {})
                    if not isinstance(subnotes, dict):
                        subnotes = {}
                    self.data[bucket][note_name]["subnotes"] = {
                        sub_name: self._normalize_note(sub_note)
                        for sub_name, sub_note in subnotes.items()
                    }
        for section_name, section in list(self.data["sections"].items()):
            if not isinstance(section, dict):
                section = {}
            notes = section.get("notes", {})
            if not isinstance(notes, dict):
                notes = {}
            self.data["sections"][section_name] = {
                "notes": {
                    note_name: self._normalize_note(note)
                    for note_name, note in notes.items()
                }
            }

    def _normalize_note(self, note: Any) -> dict[str, Any]:
        normalized = default_note()
        if not isinstance(note, dict):
            return normalized

        legacy_content = note.get("content", "")
        persistent_content = note.get("persistent_content", legacy_content)

        normalized.update(note)
        normalized["content"] = str(persistent_content or "")
        normalized["persistent_content"] = str(persistent_content or "")
        normalized["session_content"] = str(note.get("session_content", ""))
        normalized["session_date"] = str(note.get("session_date") or today_key())
        normalized["updated_at"] = str(note.get("updated_at", ""))
        normalized["pinned"] = bool(note.get("pinned", False))
        normalized["favorite"] = bool(note.get("favorite", False))
        normalized["color"] = self._valid_color(str(note.get("color", "Blue")))
        normalized["goal"] = str(note.get("goal", ""))
        normalized["attachments"] = self._normalize_attachments(note.get("attachments", []))
        return normalized

    def _normalize_attachments(self, attachments: Any) -> list[dict[str, str]]:
        if not isinstance(attachments, list):
            return []
        normalized = []
        for attachment in attachments:
            if not isinstance(attachment, dict):
                continue
            path = str(attachment.get("path", "")).strip()
            name = str(attachment.get("name", "")).strip() or Path(path).name
            attachment_type = str(attachment.get("type", "file")).strip() or "file"
            added_at = str(attachment.get("added_at", "")).strip()
            if path:
                normalized.append(
                    {
                        "type": attachment_type,
                        "name": name,
                        "path": path,
                        "added_at": added_at,
                    }
                )
        return normalized

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_name(f"{self.path.stem}.{os.getpid()}.tmp")
        with temp_path.open("w", encoding="utf-8") as file:
            json.dump(self.data, file, indent=2, ensure_ascii=False)
            file.write("\n")

        last_error: PermissionError | None = None
        for _ in range(5):
            try:
                temp_path.replace(self.path)
                return
            except PermissionError as error:
                last_error = error
                time.sleep(0.15)

        if last_error is not None:
            raise last_error

    def settings(self) -> dict[str, Any]:
        return self.data["settings"]

    def set_setting(self, key: str, value: Any) -> None:
        self.data["settings"][key] = value
        self.save()

    def global_notes(self) -> list[str]:
        existing = list(self.data["global"].keys())
        order = [
            self.clean_name(name)
            for name in self.data["settings"].get("global_note_order", [])
            if self.clean_name(name) in self.data["global"]
        ]
        missing = [name for name in existing if name not in order]
        return order + sorted(missing, key=str.casefold)

    def set_global_note_order(self, names: list[str]) -> None:
        clean_order = []
        for name in names:
            clean_name = self.clean_name(name)
            if clean_name in self.data["global"] and clean_name not in clean_order:
                clean_order.append(clean_name)
        for name in self.global_notes():
            if name not in clean_order:
                clean_order.append(name)
        self.data["settings"]["global_note_order"] = clean_order
        self.save()

    def app_notes(self) -> list[str]:
        return sorted(
            (
                name for name, note in self.data["apps"].items()
                if not self._is_hidden_auto_app_note(name, note)
            ),
            key=lambda name: (
                not self.data["apps"][name].get("favorite", False),
                not self.data["apps"][name].get("pinned", False),
                name.casefold(),
            ),
        )

    def custom_sections(self) -> list[str]:
        return sorted(self.data["sections"].keys(), key=str.casefold)

    def section_notes(self, section_name: str) -> list[str]:
        section_name = self.clean_name(section_name)
        section = self.data["sections"].setdefault(section_name, {"notes": {}})
        return sorted(section.get("notes", {}).keys(), key=str.casefold)

    def create_section(self, name: str) -> str:
        clean_name = self.clean_name(name)
        if clean_name in {"Global Notes", "App Notes"}:
            raise ValueError(f"Section name is reserved: {clean_name}")
        if clean_name in self.data["sections"]:
            raise ValueError(f"Section already exists: {clean_name}")
        self.data["sections"][clean_name] = {"notes": {}}
        self.save()
        return clean_name

    def create_section_note(self, section_name: str, note_name: str) -> str:
        section_name = self.clean_name(section_name)
        note_name = self.clean_name(note_name)
        if section_name not in self.data["sections"]:
            self.create_section(section_name)
        notes = self.data["sections"][section_name].setdefault("notes", {})
        if note_name in notes:
            raise ValueError(f"Note already exists in {section_name}: {note_name}")
        notes[note_name] = default_note()
        self.save()
        return self.encode_section_note_name(section_name, note_name)

    def ensure_app_note(self, app_name: str) -> bool:
        clean_name = self.clean_name(app_name)
        if clean_name in self.data["apps"]:
            note = self.data["apps"][clean_name]
            if not note.get("manual", False):
                note["manual"] = True
                self.save()
            return False

        self.data["apps"][clean_name] = default_app_note()
        self.save()
        return True

    def create_global_note(self, name: str) -> str:
        clean_name = self.clean_name(name)
        if clean_name in self.data["global"]:
            raise ValueError(f"Global note already exists: {clean_name}")
        if clean_name in DEFAULT_GLOBAL_NOTES:
            deleted = self.data["settings"].setdefault("deleted_default_global_notes", [])
            self.data["settings"]["deleted_default_global_notes"] = [
                item for item in deleted if item != clean_name
            ]
        self.data["global"][clean_name] = default_note()
        order = self.data["settings"].setdefault("global_note_order", [])
        if clean_name not in order:
            order.append(clean_name)
        self.save()
        return clean_name

    def create_app_subnote(self, app_name: str, subnote_name: str) -> str:
        app_name = self.clean_name(app_name)
        subnote_name = self.clean_name(subnote_name)
        self.ensure_app_note(app_name)
        subnotes = self.data["apps"][app_name].setdefault("subnotes", {})
        if subnote_name in subnotes:
            raise ValueError(f"Sub-note already exists: {subnote_name}")
        subnotes[subnote_name] = default_note()
        self.save()
        return self.encode_subnote_name(app_name, subnote_name)

    def app_subnotes(self, app_name: str) -> list[str]:
        app = self.get_note("apps", app_name)
        subnotes = app.setdefault("subnotes", {})
        return sorted(subnotes.keys(), key=str.casefold)

    def get_note(self, note_type: str, name: str) -> dict[str, Any]:
        if note_type == "app_sub":
            app_name, subnote_name = self.decode_subnote_name(name)
            if app_name not in self.data["apps"]:
                raise KeyError(f"App note does not exist: {app_name}")
            subnotes = self.data["apps"][app_name].setdefault("subnotes", {})
            if subnote_name not in subnotes:
                raise KeyError(f"App sub-note does not exist: {subnote_name}")
            return subnotes[subnote_name]

        if note_type == "section_note":
            section_name, note_name = self.decode_section_note_name(name)
            if section_name not in self.data["sections"]:
                self.create_section(section_name)
            notes = self.data["sections"][section_name].setdefault("notes", {})
            if note_name not in notes:
                notes[note_name] = default_note()
                self.save()
            return notes[note_name]

        bucket = self._bucket(note_type)
        clean_name = self.clean_name(name)
        if clean_name not in self.data[bucket]:
            if bucket == "apps":
                raise KeyError(f"App note does not exist: {clean_name}")
            else:
                self.data[bucket][clean_name] = default_note()
                self.save()
        return self.data[bucket][clean_name]

    def note_content(self, note_type: str, name: str, mode: str) -> str:
        note = self.get_note(note_type, name)
        return str(note[self._content_key(mode)])

    def update_note(self, note_type: str, name: str, mode: str, content: str) -> str:
        note = self.get_note(note_type, name)
        updated_at = now_text()
        key = self._content_key(mode)
        note[key] = content
        if mode == "persistent":
            note["content"] = content
        if mode == "session":
            note["session_date"] = today_key()
        note["updated_at"] = updated_at
        self.save()
        return updated_at

    def set_note_meta(self, note_type: str, name: str, key: str, value: Any) -> None:
        note = self.get_note(note_type, name)
        if key == "color":
            value = self._valid_color(str(value))
        elif key in {"pinned", "favorite"}:
            value = bool(value)
        note[key] = value
        note["updated_at"] = now_text()
        self.save()

    def note_attachments(self, note_type: str, name: str) -> list[dict[str, str]]:
        return list(self.get_note(note_type, name).get("attachments", []))

    def remove_attachment(self, note_type: str, name: str, attachment_path: str | Path) -> bool:
        note = self.get_note(note_type, name)
        target = str(attachment_path)
        attachments = note.get("attachments", [])
        if not isinstance(attachments, list):
            return False

        kept = [attachment for attachment in attachments if str(attachment.get("path", "")) != target]
        if len(kept) == len(attachments):
            return False

        note["attachments"] = kept
        note["updated_at"] = now_text()
        self._delete_managed_attachment_file(target)
        self.save()
        return True

    def add_attachment(self, note_type: str, name: str, source_path: str | Path, attachment_type: str) -> dict[str, str]:
        note = self.get_note(note_type, name)
        source = Path(source_path)
        if not source.exists() or not source.is_file():
            raise FileNotFoundError(str(source))

        destination_dir = self.attachments_dir() / note_type / self._safe_filename(self.clean_name(name))
        destination_dir.mkdir(parents=True, exist_ok=True)
        destination = self._unique_attachment_path(destination_dir / source.name)
        shutil.copy2(source, destination)

        attachment = {
            "type": attachment_type,
            "name": source.name,
            "path": str(destination),
            "added_at": now_text(),
        }
        note.setdefault("attachments", []).append(attachment)
        note["updated_at"] = now_text()
        self.save()
        return attachment

    def attachments_dir(self) -> Path:
        return self.path.parent / "attachments"

    def add_recent(self, note_type: str, name: str, limit: int = 6) -> None:
        note = {"type": note_type, "name": self.clean_name(name)}
        recents = [
            item for item in self.data["settings"].get("recent_notes", [])
            if item != note and isinstance(item, dict)
        ]
        recents.insert(0, note)
        self.data["settings"]["recent_notes"] = recents[:limit]
        self.save()

    def recent_notes(self) -> list[dict[str, str]]:
        valid = []
        for item in self.data["settings"].get("recent_notes", []):
            if not isinstance(item, dict):
                continue
            note_type = item.get("type")
            name = item.get("name")
            if note_type not in {"global", "apps", "app_sub", "section_note"} or not isinstance(name, str):
                continue
            if self.note_exists(note_type, name):
                valid.append({"type": note_type, "name": name})
        return valid

    def note_exists(self, note_type: str, name: str) -> bool:
        if note_type == "app_sub":
            app_name, subnote_name = self.decode_subnote_name(name)
            return subnote_name in self.data.get("apps", {}).get(app_name, {}).get("subnotes", {})
        if note_type == "section_note":
            section_name, note_name = self.decode_section_note_name(name)
            return note_name in self.data.get("sections", {}).get(section_name, {}).get("notes", {})
        clean_name = self.clean_name(name)
        bucket = self._bucket(note_type)
        if clean_name not in self.data[bucket]:
            return False
        if bucket == "apps":
            return not self._is_hidden_auto_app_note(clean_name, self.data[bucket][clean_name])
        return True

    def section_exists(self, name: str) -> bool:
        return self.clean_name(name) in self.data.get("sections", {})

    def rename_note(self, note_type: str, old_name: str, new_name: str) -> str:
        new_name = self.clean_name(new_name)
        if note_type == "global":
            if new_name in self.data["global"] and new_name != old_name:
                raise ValueError(f"Global note already exists: {new_name}")
            self.data["global"][new_name] = self.data["global"].pop(old_name)
            order = self.data["settings"].setdefault("global_note_order", [])
            self.data["settings"]["global_note_order"] = [
                new_name if item == old_name else item
                for item in order
            ]
            new_ref = new_name
        elif note_type == "apps":
            if new_name in self.data["apps"] and new_name != old_name:
                raise ValueError(f"App note already exists: {new_name}")
            self.data["apps"][new_name] = self.data["apps"].pop(old_name)
            self._rename_references("apps", old_name, "apps", new_name)
            self._rename_app_sub_references(old_name, new_name)
            self.save()
            return new_name
        elif note_type == "app_sub":
            app_name, old_subnote = self.decode_subnote_name(old_name)
            subnotes = self.data["apps"][app_name].setdefault("subnotes", {})
            if new_name in subnotes and new_name != old_subnote:
                raise ValueError(f"Sub-note already exists: {new_name}")
            subnotes[new_name] = subnotes.pop(old_subnote)
            new_ref = self.encode_subnote_name(app_name, new_name)
        elif note_type == "section_note":
            section_name, old_note = self.decode_section_note_name(old_name)
            notes = self.data["sections"][section_name].setdefault("notes", {})
            if new_name in notes and new_name != old_note:
                raise ValueError(f"Note already exists in {section_name}: {new_name}")
            notes[new_name] = notes.pop(old_note)
            new_ref = self.encode_section_note_name(section_name, new_name)
        else:
            raise ValueError(f"Unknown note type: {note_type}")

        self._rename_references(note_type, old_name, note_type, new_ref)
        self.save()
        return new_ref

    def rename_section(self, old_name: str, new_name: str) -> str:
        old_name = self.clean_name(old_name)
        new_name = self.clean_name(new_name)
        if old_name not in self.data["sections"]:
            raise ValueError(f"Section does not exist: {old_name}")
        if new_name in {"Global Notes", "App Notes"}:
            raise ValueError(f"Section name is reserved: {new_name}")
        if new_name in self.data["sections"] and new_name != old_name:
            raise ValueError(f"Section already exists: {new_name}")

        self.data["sections"][new_name] = self.data["sections"].pop(old_name)
        self._rename_section_note_references(old_name, new_name)
        self.save()
        return new_name

    def delete_note(self, note_type: str, name: str) -> None:
        if note_type == "global":
            clean_name = self.clean_name(name)
            if clean_name not in self.data["global"]:
                return
            self.data["global"].pop(clean_name)
            if clean_name in DEFAULT_GLOBAL_NOTES:
                deleted = self.data["settings"].setdefault("deleted_default_global_notes", [])
                if clean_name not in deleted:
                    deleted.append(clean_name)
            self.data["settings"]["global_note_order"] = [
                item for item in self.data["settings"].get("global_note_order", [])
                if item != clean_name
            ]
            self._remove_references("global", clean_name)
        elif note_type == "apps":
            app_name = self.clean_name(name)
            if app_name not in self.data["apps"]:
                return
            subnotes = list(self.data["apps"][app_name].get("subnotes", {}).keys())
            self.data["apps"].pop(app_name)
            self._remove_references("apps", app_name)
            for subnote_name in subnotes:
                self._remove_references("app_sub", self.encode_subnote_name(app_name, subnote_name))
        elif note_type == "app_sub":
            app_name, subnote_name = self.decode_subnote_name(name)
            subnotes = self.data.get("apps", {}).get(app_name, {}).get("subnotes", {})
            if subnote_name not in subnotes:
                return
            subnotes.pop(subnote_name)
            self._remove_references("app_sub", self.encode_subnote_name(app_name, subnote_name))
        elif note_type == "section_note":
            section_name, note_name = self.decode_section_note_name(name)
            notes = self.data.get("sections", {}).get(section_name, {}).get("notes", {})
            if note_name not in notes:
                return
            notes.pop(note_name)
            self._remove_references("section_note", self.encode_section_note_name(section_name, note_name))
        else:
            raise ValueError(f"Unknown note type: {note_type}")

        self.save()

    def delete_section(self, name: str) -> None:
        section_name = self.clean_name(name)
        section = self.data.get("sections", {}).pop(section_name, None)
        if section is None:
            return
        for note_name in section.get("notes", {}):
            self._remove_references("section_note", self.encode_section_note_name(section_name, note_name))
        self.save()

    def unfinished_session_tasks(self, note_type: str, name: str) -> int:
        content = self.get_note(note_type, name).get("session_content", "")
        return len(CHECKBOX_OPEN_RE.findall(content))

    def completed_session_tasks(self, note_type: str, name: str) -> int:
        content = self.get_note(note_type, name).get("session_content", "")
        return len(CHECKBOX_DONE_RE.findall(content))

    def has_recoverable_session(self, note_type: str, name: str) -> bool:
        note = self.get_note(note_type, name)
        session_date = note.get("session_date", today_key())
        if session_date >= today_key():
            return False
        if self.unfinished_session_tasks(note_type, name) == 0:
            return False
        key = self.recovery_key(note_type, name, session_date)
        return not self.data["settings"].get("dismissed_sessions", {}).get(key)

    def dismiss_recovery(self, note_type: str, name: str) -> None:
        note = self.get_note(note_type, name)
        key = self.recovery_key(note_type, name, note.get("session_date", today_key()))
        dismissed = self.data["settings"].setdefault("dismissed_sessions", {})
        dismissed[key] = True
        self.save()

    def resume_recovery(self, note_type: str, name: str) -> None:
        note = self.get_note(note_type, name)
        note["session_date"] = today_key()
        self.add_timeline_event("session_resumed", note_type, name)
        self.save()

    def recovery_key(self, note_type: str, name: str, session_date: str) -> str:
        return f"{note_type}:{self.clean_name(name)}:{session_date}"

    def add_timeline_event(
        self,
        event: str,
        note_type: str,
        name: str,
        detail: str = "",
    ) -> None:
        self.data["timeline"].append(
            {
                "timestamp": now_text(),
                "event": event,
                "type": note_type,
                "name": self.clean_name(name),
                "detail": detail,
            }
        )
        self.data["timeline"] = self.data["timeline"][-500:]
        self.save()

    def todays_timeline(self) -> list[dict[str, str]]:
        prefix = today_key()
        return [
            item for item in self.data.get("timeline", [])
            if isinstance(item, dict) and str(item.get("timestamp", "")).startswith(prefix)
        ]

    def todays_work_entries(self) -> list[dict[str, Any]]:
        entries = []
        for key, seconds in self.data.get("working_time", {}).get(today_key(), {}).items():
            note_type, name = self._split_note_key(key)
            entries.append(
                {
                    "type": note_type,
                    "name": name,
                    "display": self.display_name(note_type, name),
                    "seconds": int(seconds),
                }
            )
        return sorted(entries, key=lambda entry: entry["seconds"], reverse=True)

    def todays_task_stats(self) -> list[dict[str, Any]]:
        stats = []
        for note_type, name in self._iter_note_refs():
            open_tasks = self.unfinished_session_tasks(note_type, name)
            done_tasks = self.completed_session_tasks(note_type, name)
            total = open_tasks + done_tasks
            if total:
                stats.append(
                    {
                        "type": note_type,
                        "name": name,
                        "display": self.display_name(note_type, name),
                        "open": open_tasks,
                        "done": done_tasks,
                        "total": total,
                    }
                )
        return sorted(stats, key=lambda item: (-item["open"], item["display"].casefold()))

    def add_work_seconds(self, note_type: str, name: str, seconds: int) -> None:
        if seconds <= 0:
            return
        day = today_key()
        key = self.note_key(note_type, name)
        self.data["working_time"].setdefault(day, {})
        self.data["working_time"][day][key] = self.data["working_time"][day].get(key, 0) + seconds
        self.save()

    def work_seconds_today(self, note_type: str, name: str) -> int:
        return int(self.data["working_time"].get(today_key(), {}).get(self.note_key(note_type, name), 0))

    @staticmethod
    def clean_name(name: str) -> str:
        return str(name).strip() or "Unknown App"

    @staticmethod
    def note_key(note_type: str, name: str) -> str:
        return f"{note_type}:{NoteStore.clean_name(name)}"

    def _iter_note_refs(self) -> list[tuple[str, str]]:
        refs = [("global", name) for name in self.data.get("global", {})]
        for app_name, app_note in self.data.get("apps", {}).items():
            refs.append(("apps", app_name))
            for subnote_name in app_note.get("subnotes", {}):
                refs.append(("app_sub", self.encode_subnote_name(app_name, subnote_name)))
        for section_name, section in self.data.get("sections", {}).items():
            for note_name in section.get("notes", {}):
                refs.append(("section_note", self.encode_section_note_name(section_name, note_name)))
        return refs

    @staticmethod
    def _split_note_key(key: str) -> tuple[str, str]:
        if ":" not in key:
            return "apps", key
        note_type, name = key.split(":", 1)
        return note_type, name

    @staticmethod
    def _bucket(note_type: str) -> str:
        if note_type not in {"global", "apps"}:
            raise ValueError(f"Unknown note type: {note_type}")
        return note_type

    @staticmethod
    def encode_subnote_name(app_name: str, subnote_name: str) -> str:
        return f"{NoteStore.clean_name(app_name)}::{NoteStore.clean_name(subnote_name)}"

    @staticmethod
    def decode_subnote_name(name: str) -> tuple[str, str]:
        if "::" not in name:
            return NoteStore.clean_name(name), "Untitled"
        app_name, subnote_name = name.split("::", 1)
        return NoteStore.clean_name(app_name), NoteStore.clean_name(subnote_name)

    @staticmethod
    def display_name(note_type: str, name: str) -> str:
        if note_type == "app_sub":
            app_name, subnote_name = NoteStore.decode_subnote_name(name)
            return f"{app_name} / {subnote_name}"
        if note_type == "section_note":
            section_name, note_name = NoteStore.decode_section_note_name(name)
            return f"{section_name} / {note_name}"
        return NoteStore.clean_name(name)

    @staticmethod
    def encode_section_note_name(section_name: str, note_name: str) -> str:
        return f"{NoteStore.clean_name(section_name)}::{NoteStore.clean_name(note_name)}"

    @staticmethod
    def decode_section_note_name(name: str) -> tuple[str, str]:
        if "::" not in name:
            return NoteStore.clean_name(name), "Untitled"
        section_name, note_name = name.split("::", 1)
        return NoteStore.clean_name(section_name), NoteStore.clean_name(note_name)

    def _rename_references(self, old_type: str, old_name: str, new_type: str, new_name: str) -> None:
        old_key = self.note_key(old_type, old_name)
        new_key = self.note_key(new_type, new_name)

        for item in self.data["settings"].get("recent_notes", []):
            if item.get("type") == old_type and item.get("name") == old_name:
                item["type"] = new_type
                item["name"] = new_name

        for event in self.data.get("timeline", []):
            if event.get("type") == old_type and event.get("name") == old_name:
                event["type"] = new_type
                event["name"] = new_name

        for day_entries in self.data.get("working_time", {}).values():
            if old_key in day_entries:
                day_entries[new_key] = day_entries.pop(old_key)

    def _rename_app_sub_references(self, old_app_name: str, new_app_name: str) -> None:
        old_prefix = f"{old_app_name}::"
        new_prefix = f"{new_app_name}::"
        for item in self.data["settings"].get("recent_notes", []):
            if item.get("type") == "app_sub" and str(item.get("name", "")).startswith(old_prefix):
                item["name"] = new_prefix + str(item["name"])[len(old_prefix):]

        for event in self.data.get("timeline", []):
            if event.get("type") == "app_sub" and str(event.get("name", "")).startswith(old_prefix):
                event["name"] = new_prefix + str(event["name"])[len(old_prefix):]

        for day_entries in self.data.get("working_time", {}).values():
            for key in list(day_entries.keys()):
                old_key_prefix = f"app_sub:{old_prefix}"
                if key.startswith(old_key_prefix):
                    day_entries[f"app_sub:{new_prefix}{key[len(old_key_prefix):]}"] = day_entries.pop(key)

    def _rename_section_note_references(self, old_section_name: str, new_section_name: str) -> None:
        old_prefix = f"{old_section_name}::"
        new_prefix = f"{new_section_name}::"
        for item in self.data["settings"].get("recent_notes", []):
            if item.get("type") == "section_note" and str(item.get("name", "")).startswith(old_prefix):
                item["name"] = new_prefix + str(item["name"])[len(old_prefix):]

        for event in self.data.get("timeline", []):
            if event.get("type") == "section_note" and str(event.get("name", "")).startswith(old_prefix):
                event["name"] = new_prefix + str(event["name"])[len(old_prefix):]

        for day_entries in self.data.get("working_time", {}).values():
            for key in list(day_entries.keys()):
                old_key_prefix = f"section_note:{old_prefix}"
                if key.startswith(old_key_prefix):
                    day_entries[f"section_note:{new_prefix}{key[len(old_key_prefix):]}"] = day_entries.pop(key)

    def _remove_references(self, note_type: str, name: str) -> None:
        self.data["settings"]["recent_notes"] = [
            item for item in self.data["settings"].get("recent_notes", [])
            if not (item.get("type") == note_type and item.get("name") == name)
        ]

        note_key = self.note_key(note_type, name)
        for day_entries in self.data.get("working_time", {}).values():
            day_entries.pop(note_key, None)

        dismissed = self.data["settings"].get("dismissed_sessions", {})
        prefix = f"{note_type}:{self.clean_name(name)}:"
        for key in list(dismissed.keys()):
            if key.startswith(prefix):
                dismissed.pop(key, None)

    @staticmethod
    def _content_key(mode: str) -> str:
        if mode == "session":
            return "session_content"
        if mode == "persistent":
            return "persistent_content"
        raise ValueError(f"Unknown note mode: {mode}")

    @staticmethod
    def _valid_color(color: str) -> str:
        return color if color in COLOR_NAMES else "Blue"

    @staticmethod
    def _is_empty_app_note(note: dict[str, Any]) -> bool:
        subnotes = note.get("subnotes", {})
        return (
            not str(note.get("content", "")).strip()
            and not str(note.get("persistent_content", "")).strip()
            and not str(note.get("session_content", "")).strip()
            and not str(note.get("goal", "")).strip()
            and not note.get("attachments")
            and not note.get("pinned", False)
            and not note.get("favorite", False)
            and (not isinstance(subnotes, dict) or not subnotes)
        )

    def _is_hidden_auto_app_note(self, name: str, note: dict[str, Any]) -> bool:
        if note.get("manual", False):
            return False
        if self._is_empty_app_note(note):
            return True
        return False

    @staticmethod
    def _safe_filename(value: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
        return safe or "note"

    def _delete_managed_attachment_file(self, attachment_path: str) -> None:
        try:
            path = Path(attachment_path).resolve()
            root = self.attachments_dir().resolve()
            if path.is_file() and (path == root or root in path.parents):
                path.unlink()
        except OSError:
            pass

    @staticmethod
    def _unique_attachment_path(path: Path) -> Path:
        if not path.exists():
            return path
        stem = path.stem
        suffix = path.suffix
        for index in range(1, 1000):
            candidate = path.with_name(f"{stem}_{index}{suffix}")
            if not candidate.exists():
                return candidate
        return path.with_name(f"{stem}_{int(time.time())}{suffix}")

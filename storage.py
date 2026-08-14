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
        "previous_session_content": "",
        "previous_session_date": "",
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


def default_project_context() -> dict[str, Any]:
    context = default_note()
    context.update(
        {
            "description": "",
            "linked_applications": [],
            "linked_executables": [],
            "window_title_patterns": [],
            "linked_folders": [],
            "tasks": [],
            "captures": [],
            "pinned_resources": [],
            "recent_files": [],
            "recent_searches": [],
            "saved_snippets": [],
            "last_important_note": "",
            "last_active_at": "",
            "goal_updated_at": "",
            "sessions": [],
            "active_session": None,
            "restore_settings": {"show_on_activate": False},
            "resurfacing_feedback": {},
            "subnotes": {},
            "manual": True,
            "completed": False,
            "migration_source": "",
        }
    )
    return context


def default_data() -> dict[str, Any]:
    return {
        "schema_version": 2,
        "settings": {
            "show_global_notes": True,
            "auto_context": True,
            "overlay_mode": False,
            "overlay_opacity": 0.94,
            "overlay_hotkey": "Ctrl+Alt+Space",
            "browser_url_context": False,
            "quick_capture_hotkey": "Ctrl+Alt+Space",
            "dismissed_sessions": {},
            "dismissed_resume_contexts": {},
            "recent_notes": [],
            "global_note_order": list(DEFAULT_GLOBAL_NOTES),
            "deleted_default_global_notes": [],
            "last_project_context": "",
        },
        "global": {
            name: default_note()
            for name in DEFAULT_GLOBAL_NOTES
        },
        "apps": {},
        "projects": {},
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
        self._close_stale_active_sessions()
        self._begin_new_session()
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
        if not isinstance(self.data.get("projects"), dict):
            self.data["projects"] = {}
        self._migrate_app_notes_to_projects()
        if not isinstance(self.data.get("sections"), dict):
            self.data["sections"] = {}
        if not isinstance(self.data.get("timeline"), list):
            self.data["timeline"] = []
        if not isinstance(self.data.get("working_time"), dict):
            self.data["working_time"] = {}

        for bucket in ("global",):
            for note_name, note in list(self.data[bucket].items()):
                self.data[bucket][note_name] = self._normalize_note(note)
        for project_name, project in list(self.data["projects"].items()):
            self.data["projects"][project_name] = self._normalize_project(project)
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
        self.data["schema_version"] = 2

    def _migrate_app_notes_to_projects(self) -> None:
        """Move legacy App Notes into explicit, user-owned Project Contexts once."""
        apps = self.data.get("apps", {})
        projects = self.data.get("projects", {})
        if not isinstance(apps, dict) or not apps:
            return

        for app_name, app_note in list(apps.items()):
            clean_name = self.clean_name(app_name)
            target_name = clean_name
            suffix = 2
            while target_name in projects:
                target_name = f"{clean_name} ({suffix})"
                suffix += 1
            project = default_project_context()
            if isinstance(app_note, dict):
                project.update(deepcopy(app_note))
            project["linked_applications"] = self._string_list(
                project.get("linked_applications", []) or [clean_name]
            )
            project["migration_source"] = "App Notes"
            project["manual"] = True
            projects[target_name] = project
            self._rename_references("apps", clean_name, "project", target_name)
            self._rename_prefixed_references(
                "app_sub", clean_name, "project_sub", target_name
            )

        self.data["projects"] = projects
        self.data["apps"] = {}

    def _normalize_project(self, project: Any) -> dict[str, Any]:
        normalized = default_project_context()
        if isinstance(project, dict):
            normalized.update(project)
        normalized.update(self._normalize_note(project))
        for key in (
            "linked_applications",
            "linked_executables",
            "window_title_patterns",
            "linked_folders",
        ):
            normalized[key] = self._string_list(normalized.get(key, []))
        for key in (
            "tasks",
            "captures",
            "pinned_resources",
            "recent_files",
            "recent_searches",
            "saved_snippets",
            "sessions",
        ):
            value = normalized.get(key, [])
            normalized[key] = [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []
        normalized["description"] = str(normalized.get("description", ""))
        normalized["last_important_note"] = str(normalized.get("last_important_note", ""))
        normalized["last_active_at"] = str(normalized.get("last_active_at", ""))
        normalized["goal_updated_at"] = str(normalized.get("goal_updated_at", ""))
        normalized["manual"] = True
        normalized["completed"] = bool(normalized.get("completed", False))
        restore = normalized.get("restore_settings", {})
        normalized["restore_settings"] = restore if isinstance(restore, dict) else {"show_on_activate": False}
        normalized["restore_settings"].setdefault("show_on_activate", False)
        feedback = normalized.get("resurfacing_feedback", {})
        normalized["resurfacing_feedback"] = feedback if isinstance(feedback, dict) else {}
        active = normalized.get("active_session")
        normalized["active_session"] = active if isinstance(active, dict) else None
        subnotes = normalized.get("subnotes", {})
        if not isinstance(subnotes, dict):
            subnotes = {}
        normalized["subnotes"] = {
            sub_name: self._normalize_note(sub_note)
            for sub_name, sub_note in subnotes.items()
        }
        return normalized

    @staticmethod
    def _string_list(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        result: list[str] = []
        for item in value:
            text = str(item).strip()
            if text and text not in result:
                result.append(text)
        return result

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
        normalized["previous_session_content"] = str(
            note.get("previous_session_content", "")
        )
        normalized["previous_session_date"] = str(
            note.get("previous_session_date", "")
        )
        normalized["updated_at"] = str(note.get("updated_at", ""))
        normalized["pinned"] = bool(note.get("pinned", False))
        normalized["favorite"] = bool(note.get("favorite", False))
        normalized["color"] = self._valid_color(str(note.get("color", "Blue")))
        normalized["goal"] = str(note.get("goal", ""))
        normalized["attachments"] = self._normalize_attachments(note.get("attachments", []))
        return normalized

    def _begin_new_session(self) -> None:
        """Clear active Session notes while retaining unfinished tasks for recovery."""
        for note_type, name in self._iter_note_refs():
            note = self.get_note(note_type, name)
            session_content = str(note.get("session_content", ""))

            if session_content.strip():
                if CHECKBOX_OPEN_RE.search(session_content):
                    note["previous_session_content"] = session_content
                    note["previous_session_date"] = str(
                        note.get("session_date") or today_key()
                    )
                else:
                    note["previous_session_content"] = ""
                    note["previous_session_date"] = ""
                note["session_content"] = ""

            note["session_date"] = today_key()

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
        """Compatibility alias for callers from the pre-project UI."""
        return self.project_contexts()

    def project_contexts(self) -> list[str]:
        return sorted(
            (
                name for name, note in self.data["projects"].items()
                if not self._is_hidden_auto_app_note(name, note)
            ),
            key=lambda name: (
                not self.data["projects"][name].get("favorite", False),
                not self.data["projects"][name].get("pinned", False),
                name.casefold(),
            ),
        )

    def create_project_context(
        self,
        name: str,
        description: str = "",
        linked_applications: list[str] | None = None,
        linked_executables: list[str] | None = None,
        window_title_patterns: list[str] | None = None,
        linked_folders: list[str] | None = None,
        restore_settings: dict[str, Any] | None = None,
    ) -> str:
        clean_name = self.clean_name(name)
        if clean_name in self.data["projects"]:
            raise ValueError(f"Project Context already exists: {clean_name}")
        project = default_project_context()
        project["description"] = str(description).strip()
        project["linked_applications"] = self._string_list(linked_applications or [])
        project["linked_executables"] = self._string_list(linked_executables or [])
        project["window_title_patterns"] = self._string_list(window_title_patterns or [])
        project["linked_folders"] = self._string_list(linked_folders or [])
        if isinstance(restore_settings, dict):
            project["restore_settings"].update(restore_settings)
        project["last_active_at"] = now_text()
        self.data["projects"][clean_name] = project
        self.add_timeline_event("context_created", "project", clean_name)
        return clean_name

    def update_project_context(self, name: str, **changes: Any) -> None:
        project = self.get_note("project", name)
        allowed = {
            "description",
            "linked_applications",
            "linked_executables",
            "window_title_patterns",
            "linked_folders",
            "restore_settings",
        }
        for key, value in changes.items():
            if key not in allowed:
                continue
            if key == "description":
                project[key] = str(value).strip()
            elif key == "restore_settings":
                project[key] = value if isinstance(value, dict) else {"show_on_activate": False}
                project[key].setdefault("show_on_activate", False)
            else:
                project[key] = self._string_list(value)
        project["updated_at"] = now_text()
        self.save()

    def project_subnotes(self, project_name: str) -> list[str]:
        project = self.get_note("project", project_name)
        return sorted(project.setdefault("subnotes", {}).keys(), key=str.casefold)

    def create_project_subnote(self, project_name: str, subnote_name: str) -> str:
        project_name = self.clean_name(project_name)
        subnote_name = self.clean_name(subnote_name)
        project = self.get_note("project", project_name)
        subnotes = project.setdefault("subnotes", {})
        if subnote_name in subnotes:
            raise ValueError(f"Sub-note already exists: {subnote_name}")
        subnotes[subnote_name] = default_note()
        self.save()
        return self.encode_subnote_name(project_name, subnote_name)

    def custom_sections(self) -> list[str]:
        return sorted(self.data["sections"].keys(), key=str.casefold)

    def section_notes(self, section_name: str) -> list[str]:
        section_name = self.clean_name(section_name)
        section = self.data["sections"].setdefault(section_name, {"notes": {}})
        return sorted(section.get("notes", {}).keys(), key=str.casefold)

    def create_section(self, name: str) -> str:
        clean_name = self.clean_name(name)
        if clean_name in {"Global Notes", "App Notes", "Project Contexts"}:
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
        """Compatibility wrapper: explicit creation only, never detector-driven."""
        clean_name = self.clean_name(app_name)
        if clean_name in self.data["projects"]:
            note = self.data["projects"][clean_name]
            if not note.get("manual", False):
                note["manual"] = True
                self.save()
            return False

        project = default_project_context()
        project["linked_applications"] = [clean_name]
        self.data["projects"][clean_name] = project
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
        self.ensure_app_note(app_name)
        return self.create_project_subnote(app_name, subnote_name)

    def app_subnotes(self, app_name: str) -> list[str]:
        return self.project_subnotes(app_name)

    def get_note(self, note_type: str, name: str) -> dict[str, Any]:
        if note_type in {"app_sub", "project_sub"}:
            app_name, subnote_name = self.decode_subnote_name(name)
            if app_name not in self.data["projects"]:
                raise KeyError(f"Project Context does not exist: {app_name}")
            subnotes = self.data["projects"][app_name].setdefault("subnotes", {})
            if subnote_name not in subnotes:
                raise KeyError(f"Project sub-note does not exist: {subnote_name}")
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
            if note_type not in {"global", "apps", "app_sub", "project", "project_sub", "section_note"} or not isinstance(name, str):
                continue
            if self.note_exists(note_type, name):
                valid.append({"type": note_type, "name": name})
        return valid

    def note_exists(self, note_type: str, name: str) -> bool:
        if note_type in {"app_sub", "project_sub"}:
            app_name, subnote_name = self.decode_subnote_name(name)
            return subnote_name in self.data.get("projects", {}).get(app_name, {}).get("subnotes", {})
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
        elif note_type in {"apps", "project"}:
            if new_name in self.data["projects"] and new_name != old_name:
                raise ValueError(f"Project Context already exists: {new_name}")
            self.data["projects"][new_name] = self.data["projects"].pop(old_name)
            self._rename_references(note_type, old_name, "project", new_name)
            self._rename_prefixed_references(
                "app_sub" if note_type == "apps" else "project_sub",
                old_name,
                "project_sub",
                new_name,
            )
            self.save()
            return new_name
        elif note_type in {"app_sub", "project_sub"}:
            app_name, old_subnote = self.decode_subnote_name(old_name)
            subnotes = self.data["projects"][app_name].setdefault("subnotes", {})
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
        if new_name in {"Global Notes", "App Notes", "Project Contexts"}:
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
        elif note_type in {"apps", "project"}:
            app_name = self.clean_name(name)
            if app_name not in self.data["projects"]:
                return
            subnotes = list(self.data["projects"][app_name].get("subnotes", {}).keys())
            self.data["projects"].pop(app_name)
            self._remove_references(note_type, app_name)
            for subnote_name in subnotes:
                self._remove_references(
                    "app_sub" if note_type == "apps" else "project_sub",
                    self.encode_subnote_name(app_name, subnote_name),
                )
        elif note_type in {"app_sub", "project_sub"}:
            app_name, subnote_name = self.decode_subnote_name(name)
            subnotes = self.data.get("projects", {}).get(app_name, {}).get("subnotes", {})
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

    def recoverable_session_tasks(self, note_type: str, name: str) -> int:
        content = self.get_note(note_type, name).get("previous_session_content", "")
        return len(CHECKBOX_OPEN_RE.findall(content))

    def has_recoverable_session(self, note_type: str, name: str) -> bool:
        return self.recoverable_session_tasks(note_type, name) > 0

    def dismiss_recovery(self, note_type: str, name: str) -> None:
        note = self.get_note(note_type, name)
        note["previous_session_content"] = ""
        note["previous_session_date"] = ""
        self.save()

    def resume_recovery(self, note_type: str, name: str) -> None:
        note = self.get_note(note_type, name)
        previous_content = str(note.get("previous_session_content", ""))
        current_content = str(note.get("session_content", ""))
        if previous_content.strip() and current_content.strip():
            note["session_content"] = (
                f"{previous_content.rstrip()}\n\n{current_content.lstrip()}"
            )
        elif previous_content.strip():
            note["session_content"] = previous_content
        note["previous_session_content"] = ""
        note["previous_session_date"] = ""
        note["session_date"] = today_key()
        note["updated_at"] = now_text()
        self.add_timeline_event("session_resumed", note_type, name)

    def recovery_key(self, note_type: str, name: str, session_date: str) -> str:
        return f"{note_type}:{self.clean_name(name)}:{session_date}"

    def add_timeline_event(
        self,
        event: str,
        note_type: str,
        name: str,
        detail: str = "",
    ) -> None:
        meaningful_events = {
            "context_created",
            "context_started",
            "context_resumed",
            "important_file_opened",
            "search_performed",
            "capture_created",
            "task_created",
            "task_completed",
            "goal_updated",
            "file_pinned",
            "session_resumed",
            "session_ended",
            "workspace_resumed",
        }
        if event not in meaningful_events:
            return
        timeline_item = {
                "timestamp": now_text(),
                "event": event,
                "type": note_type,
                "name": self.clean_name(name),
                "detail": detail,
            }
        if note_type in {"project", "apps"}:
            project = self.data.get("projects", {}).get(self.clean_name(name), {})
            active = project.get("active_session") if isinstance(project, dict) else None
            if isinstance(active, dict):
                timeline_item["session_id"] = str(active.get("id", ""))
            elif event == "session_ended" and project.get("sessions"):
                timeline_item["session_id"] = str(project["sessions"][-1].get("id", ""))
        self.data["timeline"].append(timeline_item)
        self.data["timeline"] = self.data["timeline"][-500:]
        self.save()

    def todays_timeline(self) -> list[dict[str, str]]:
        prefix = today_key()
        return [
            item for item in self.meaningful_timeline()
            if str(item.get("timestamp", "")).startswith(prefix)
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

    def match_project_context(self, observation: dict[str, Any]) -> dict[str, Any]:
        """Return deterministic candidates; the UI owns ambiguous user choice."""
        title = str(observation.get("title", "")).strip()
        executable = Path(str(observation.get("executable", ""))).name.casefold()
        application = str(observation.get("application", "")).strip().casefold()
        observed_paths = [
            str(observation.get("current_path", "")).strip(),
            str(observation.get("process_path", "")).strip(),
        ]

        stages: list[tuple[str, list[str]]] = []
        title_matches = [
            name for name in self.project_contexts()
            if self._title_matches(title, self.data["projects"][name].get("window_title_patterns", []))
        ]
        stages.append(("window title", title_matches))

        executable_matches = []
        for name in self.project_contexts():
            project = self.data["projects"][name]
            executables = {
                Path(item).name.casefold()
                for item in project.get("linked_executables", [])
            }
            applications = {
                str(item).casefold() for item in project.get("linked_applications", [])
            }
            if (executable and executable in executables) or (
                application and application in applications
            ):
                executable_matches.append(name)
        stages.append(("executable", executable_matches))

        path_matches = []
        for name in self.project_contexts():
            folders = self.data["projects"][name].get("linked_folders", [])
            if any(
                self._path_is_within(observed_path, folder)
                for observed_path in observed_paths
                for folder in folders
                if observed_path and folder
            ) or any(
                len(Path(folder).name.strip()) >= 3
                and Path(folder).name.casefold() in title.casefold()
                for folder in folders
                if str(folder).strip() and title
            ):
                path_matches.append(name)
        stages.append(("path or folder", path_matches))

        for priority, (reason, matches) in enumerate(stages, start=1):
            unique = list(dict.fromkeys(matches))
            if unique:
                return {
                    "match": unique[0] if len(unique) == 1 else "",
                    "candidates": unique,
                    "ambiguous": len(unique) > 1,
                    "priority": priority,
                    "reason": reason,
                }
        return {"match": "", "candidates": [], "ambiguous": False, "priority": 0, "reason": "no association"}

    def start_context_session(self, project_name: str, resumed: bool = False) -> dict[str, Any]:
        project_name = self.clean_name(project_name)
        project = self.get_note("project", project_name)
        if project.get("completed", False):
            if not resumed:
                return {}
            project["completed"] = False
        for other_name in self.project_contexts():
            if other_name != project_name and self.data["projects"][other_name].get("active_session"):
                self.end_context_session(other_name)
        active = project.get("active_session")
        if isinstance(active, dict):
            active["last_seen_at"] = now_text()
            project["last_active_at"] = active["last_seen_at"]
            if resumed:
                self.add_timeline_event("context_resumed", "project", project_name)
            else:
                self.save()
            return active
        timestamp = now_text()
        active = {
            "id": self._new_id("session"),
            "started_at": timestamp,
            "last_seen_at": timestamp,
            "ended_at": "",
            "duration_seconds": 0,
            "goal": str(project.get("goal", "")),
            "files": [],
            "searches": [],
            "snippets": [],
            "unfinished_tasks": [],
            "important_note": str(project.get("last_important_note", "")),
            "issues": [],
        }
        project["active_session"] = active
        project["last_active_at"] = timestamp
        self.data["settings"]["last_project_context"] = project_name
        self.add_timeline_event(
            "context_resumed" if resumed else "context_started",
            "project",
            project_name,
        )
        return active

    def touch_context_session(self, project_name: str) -> None:
        project = self.get_note("project", project_name)
        active = project.get("active_session")
        if not isinstance(active, dict):
            self.start_context_session(project_name)
            return
        timestamp = now_text()
        active["last_seen_at"] = timestamp
        project["last_active_at"] = timestamp
        self.save()

    def end_context_session(self, project_name: str) -> dict[str, Any] | None:
        project = self.get_note("project", project_name)
        active = project.get("active_session")
        if not isinstance(active, dict):
            return None
        ended = now_text()
        active["ended_at"] = ended
        active["last_seen_at"] = ended
        active["duration_seconds"] = max(
            0,
            int((self._parse_time(ended) - self._parse_time(str(active.get("started_at", ended)))).total_seconds()),
        )
        active["unfinished_tasks"] = [
            task for task in project.get("tasks", []) if not task.get("completed", False)
        ]
        active["issues"] = [
            capture for capture in project.get("captures", [])
            if not capture.get("resolved", False)
            and str(capture.get("kind", "")).casefold() in {"issue", "error"}
        ]
        project.setdefault("sessions", []).append(deepcopy(active))
        project["sessions"] = project["sessions"][-50:]
        project["active_session"] = None
        project["last_active_at"] = ended
        self.add_timeline_event(
            "session_ended",
            "project",
            project_name,
            self.format_duration(int(active["duration_seconds"])),
        )
        return active

    def _close_stale_active_sessions(self) -> None:
        for project_name in list(self.data.get("projects", {})):
            project = self.data["projects"][project_name]
            active = project.get("active_session")
            if not isinstance(active, dict):
                continue
            ended = str(active.get("last_seen_at") or active.get("started_at") or now_text())
            active["ended_at"] = ended
            active["duration_seconds"] = max(
                0,
                int((self._parse_time(ended) - self._parse_time(str(active.get("started_at", ended)))).total_seconds()),
            )
            project.setdefault("sessions", []).append(deepcopy(active))
            project["sessions"] = project["sessions"][-50:]
            project["active_session"] = None

    def add_project_task(
        self,
        project_name: str,
        text: str,
        priority: str = "normal",
        pinned: bool = False,
    ) -> dict[str, Any]:
        project = self.get_note("project", project_name)
        task = {
            "id": self._new_id("task"),
            "text": str(text).strip(),
            "priority": str(priority).strip().lower() or "normal",
            "pinned": bool(pinned),
            "completed": False,
            "created_at": now_text(),
            "completed_at": "",
            "frequency": 0,
        }
        if not task["text"]:
            raise ValueError("Task cannot be empty")
        project.setdefault("tasks", []).append(task)
        self.add_timeline_event("task_created", "project", project_name, task["text"][:120])
        return task

    def set_project_task_completed(self, project_name: str, task_id: str, completed: bool) -> None:
        project = self.get_note("project", project_name)
        for task in project.get("tasks", []):
            if str(task.get("id")) != str(task_id):
                continue
            task["completed"] = bool(completed)
            task["completed_at"] = now_text() if completed else ""
            if completed:
                self.add_timeline_event("task_completed", "project", project_name, str(task.get("text", ""))[:120])
            else:
                self.save()
            return
        raise KeyError(f"Task does not exist: {task_id}")

    def add_capture(self, project_name: str, text: str, kind: str = "capture") -> dict[str, Any]:
        project = self.get_note("project", project_name)
        capture = {
            "id": self._new_id("capture"),
            "text": str(text).strip(),
            "kind": str(kind).strip().lower() or "capture",
            "created_at": now_text(),
            "resolved": False,
            "pinned": False,
        }
        if not capture["text"]:
            raise ValueError("Capture cannot be empty")
        project.setdefault("captures", []).append(capture)
        self.add_timeline_event("capture_created", "project", project_name, capture["text"][:120])
        return capture

    def record_recent_file(self, project_name: str, path: str | Path, important: bool = False) -> None:
        project = self.get_note("project", project_name)
        text_path = str(Path(path))
        item = {"path": text_path, "opened_at": now_text(), "important": bool(important)}
        project["recent_files"] = [
            existing for existing in project.get("recent_files", [])
            if str(existing.get("path", "")).casefold() != text_path.casefold()
        ]
        project["recent_files"].insert(0, item)
        project["recent_files"] = project["recent_files"][:20]
        active = project.get("active_session")
        if isinstance(active, dict):
            active.setdefault("files", []).insert(0, item)
            active["files"] = active["files"][:10]
        if important:
            self.add_timeline_event("important_file_opened", "project", project_name, text_path)
        else:
            self.save()

    def pin_project_resource(self, project_name: str, location: str, resource_type: str = "file", label: str = "") -> None:
        project = self.get_note("project", project_name)
        item = {
            "id": self._new_id("resource"),
            "type": str(resource_type),
            "location": str(location),
            "label": str(label).strip() or Path(str(location)).name or str(location),
            "pinned_at": now_text(),
            "pinned": True,
        }
        project["pinned_resources"] = [
            existing for existing in project.get("pinned_resources", [])
            if str(existing.get("location", "")).casefold() != str(location).casefold()
        ]
        project["pinned_resources"].insert(0, item)
        self.add_timeline_event("file_pinned", "project", project_name, str(location))

    def record_search(self, project_name: str, query: str, scope: str, result_count: int) -> None:
        project = self.get_note("project", project_name)
        item = {
            "query": str(query),
            "scope": str(scope),
            "result_count": int(result_count),
            "searched_at": now_text(),
        }
        project.setdefault("recent_searches", []).insert(0, item)
        project["recent_searches"] = project["recent_searches"][:20]
        active = project.get("active_session")
        if isinstance(active, dict):
            active.setdefault("searches", []).insert(0, item)
            active["searches"] = active["searches"][:10]
        self.add_timeline_event("search_performed", "project", project_name, str(query)[:120])

    def save_snippet(self, project_name: str, text: str, source: str = "") -> dict[str, Any]:
        project = self.get_note("project", project_name)
        item = {"id": self._new_id("snippet"), "text": str(text), "source": str(source), "saved_at": now_text()}
        project.setdefault("saved_snippets", []).insert(0, item)
        project["saved_snippets"] = project["saved_snippets"][:50]
        active = project.get("active_session")
        if isinstance(active, dict):
            active.setdefault("snippets", []).insert(0, item)
        self.save()
        return item

    def set_project_goal(self, project_name: str, goal: str) -> None:
        project = self.get_note("project", project_name)
        project["goal"] = str(goal).strip()
        project["goal_updated_at"] = now_text()
        project["updated_at"] = project["goal_updated_at"]
        self.add_timeline_event("goal_updated", "project", project_name, project["goal"][:120])

    def set_important_note(self, project_name: str, text: str) -> None:
        project = self.get_note("project", project_name)
        project["last_important_note"] = str(text).strip()
        active = project.get("active_session")
        if isinstance(active, dict):
            active["important_note"] = project["last_important_note"]
        self.save()

    def resume_context_summary(self, project_name: str) -> dict[str, Any]:
        project = self.get_note("project", project_name)
        sessions = project.get("sessions", [])
        previous = sessions[-1] if sessions else {}
        timeline = self.meaningful_timeline(project_name)[-8:]
        unfinished = [task for task in project.get("tasks", []) if not task.get("completed", False)]
        unfinished.extend(self._derived_checkbox_tasks(project))
        issues = [
            item for item in project.get("captures", [])
            if not item.get("resolved", False)
            and str(item.get("kind", "")).casefold() in {"issue", "error"}
        ]
        return {
            "project": self.clean_name(project_name),
            "last_active": str(project.get("last_active_at", "")),
            "previous_session_duration": int(previous.get("duration_seconds", 0) or 0),
            "previous_session_id": str(previous.get("id", "")),
            "last_goal": str(previous.get("goal") or project.get("goal", "")),
            "last_files": list(previous.get("files") or project.get("recent_files", []))[:5],
            "last_searches": list(previous.get("searches") or project.get("recent_searches", []))[:5],
            "last_snippets": list(previous.get("snippets") or project.get("saved_snippets", []))[:3],
            "unfinished_tasks": unfinished[:8],
            "important_note": str(previous.get("important_note") or project.get("last_important_note", "")),
            "issues": issues[:5],
            "timeline": timeline,
        }

    def meaningful_timeline(self, project_name: str = "") -> list[dict[str, Any]]:
        allowed = {
            "context_created", "context_started", "context_resumed", "important_file_opened",
            "search_performed", "capture_created", "task_created", "task_completed",
            "goal_updated", "file_pinned", "session_resumed", "session_ended", "workspace_resumed",
        }
        result = []
        for item in self.data.get("timeline", []):
            if not isinstance(item, dict) or item.get("event") not in allowed:
                continue
            if project_name and not (
                item.get("type") in {"project", "apps"}
                and self.clean_name(str(item.get("name", ""))) == self.clean_name(project_name)
            ):
                continue
            result.append(item)
        return result

    def workspace_restore_plan(self, project_name: str) -> list[dict[str, Any]]:
        project = self.get_note("project", project_name)
        resources: list[dict[str, Any]] = []
        for folder in project.get("linked_folders", []):
            resources.append({"type": "folder", "label": Path(folder).name or folder, "location": folder, "selected": True})
        for item in project.get("pinned_resources", []):
            resources.append({
                "type": str(item.get("type", "file")),
                "label": str(item.get("label") or item.get("location", "")),
                "location": str(item.get("location", "")),
                "selected": True,
            })
        known = {str(item.get("location", "")).casefold() for item in resources}
        for item in project.get("recent_files", [])[:5]:
            location = str(item.get("path", ""))
            if location and location.casefold() not in known:
                resources.append({"type": "file", "label": Path(location).name, "location": location, "selected": False})
        if str(project.get("session_content", "")).strip() or str(project.get("previous_session_content", "")).strip():
            resources.append({"type": "note", "label": "Session Notes", "location": "session", "selected": True})
        if str(project.get("persistent_content", "")).strip():
            resources.append({"type": "note", "label": "Persistent Notes", "location": "persistent", "selected": True})
        for task in [item for item in project.get("tasks", []) if not item.get("completed", False)][:5]:
            resources.append({"type": "task", "label": str(task.get("text", "Untitled task")), "location": str(task.get("id", "")), "selected": False})
        return resources

    def set_context_completed(self, project_name: str, completed: bool) -> None:
        project = self.get_note("project", project_name)
        project["completed"] = bool(completed)
        project["updated_at"] = now_text()
        if completed and isinstance(project.get("active_session"), dict):
            self.end_context_session(project_name)
        else:
            self.save()

    def context_health(self, project_name: str) -> dict[str, Any]:
        project = self.get_note("project", project_name)
        now = datetime.now()
        unfinished = [task for task in project.get("tasks", []) if not task.get("completed", False)]
        unfinished.extend(self._derived_checkbox_tasks(project))
        ages = [max(0, (now - self._parse_time(str(task.get("created_at", now_text())))).days) for task in unfinished]
        oldest_task_age = max(ages, default=0)
        last_active = self._parse_time(str(project.get("last_active_at") or project.get("updated_at") or now_text()))
        days_inactive = max(0, (now - last_active).days)
        unresolved = [item for item in project.get("captures", []) if not item.get("resolved", False)]
        goal_age = 0
        if project.get("goal"):
            goal_age = max(0, (now - self._parse_time(str(project.get("goal_updated_at") or project.get("updated_at") or now_text()))).days)
        recent_completions = sum(
            1 for task in project.get("tasks", [])
            if task.get("completed", False)
            and (now - self._parse_time(str(task.get("completed_at") or now_text()))).days <= 14
        )

        reasons: list[str] = []
        if project.get("completed", False):
            state = "Completed"
            reasons.append("Project ditandai selesai")
        elif isinstance(project.get("active_session"), dict):
            state = "Active"
            reasons.append("Session sedang aktif")
        elif days_inactive >= 30:
            state = "Stale"
            reasons.append(f"Tidak aktif selama {days_inactive} hari")
        elif len(unfinished) >= 5 or oldest_task_age >= 14 or len(unresolved) >= 3:
            state = "Needs Attention"
            if len(unfinished) >= 5:
                reasons.append(f"{len(unfinished)} task belum selesai")
            if oldest_task_age >= 14:
                reasons.append(f"Task tertua berumur {oldest_task_age} hari")
            if len(unresolved) >= 3:
                reasons.append(f"{len(unresolved)} capture/issue belum selesai")
        else:
            state = "On Track"
            reasons.append("Tidak ada ambang perhatian yang terlewati")
        return {
            "state": state,
            "reasons": reasons,
            "unfinished_count": len(unfinished),
            "oldest_task_age": oldest_task_age,
            "days_inactive": days_inactive,
            "unresolved_count": len(unresolved),
            "goal_age": goal_age,
            "recent_completions": recent_completions,
        }

    def resurfacing_items(self, project_name: str, limit: int = 3) -> list[dict[str, Any]]:
        project = self.get_note("project", project_name)
        now = datetime.now()
        feedback = project.get("resurfacing_feedback", {})
        candidates: list[dict[str, Any]] = []

        def add_candidate(item_id: str, kind: str, title: str, timestamp: str, *, pinned: bool = False, unfinished: bool = False, current_goal: bool = False, previous_session: bool = False, priority: str = "normal", frequency: int = 0) -> None:
            item_feedback = feedback.get(item_id, {}) if isinstance(feedback, dict) else {}
            if item_feedback.get("hidden"):
                return
            snooze_text = str(item_feedback.get("snoozed_until", "")).strip()
            snoozed_until = self._parse_time(snooze_text) if snooze_text else None
            if snoozed_until and snoozed_until > now:
                return
            score = 1
            reasons = ["current context +1"]
            if pinned or item_feedback.get("pinned"):
                score += 5; reasons.append("pinned +5")
            if unfinished:
                score += 4; reasons.append("unfinished +4")
            if current_goal:
                score += 4; reasons.append("current goal +4")
            if previous_session:
                score += 3; reasons.append("previous session +3")
            if str(priority).casefold() == "high":
                score += 2; reasons.append("high priority +2")
            age_days = max(0, (now - self._parse_time(timestamp or now_text())).days)
            if age_days <= 1:
                score += 2; reasons.append("within 24h +2")
            elif age_days > 30:
                score -= 2; reasons.append("older than 30d -2")
            total_frequency = int(frequency) + int(item_feedback.get("frequency", 0) or 0)
            if total_frequency:
                boost = min(2, max(0, total_frequency))
                score += boost; reasons.append(f"frequency +{boost}")
            candidates.append({"id": item_id, "kind": kind, "title": title, "score": score, "reasons": reasons})

        if project.get("goal"):
            add_candidate("goal", "goal", str(project["goal"]), str(project.get("goal_updated_at", "")), current_goal=True)
        for task in project.get("tasks", []):
            if not task.get("completed", False):
                add_candidate(str(task.get("id")), "task", str(task.get("text", "")), str(task.get("created_at", "")), pinned=bool(task.get("pinned")), unfinished=True, priority=str(task.get("priority", "normal")), frequency=int(task.get("frequency", 0) or 0))
        for resource in project.get("pinned_resources", []):
            add_candidate(str(resource.get("id")), "resource", str(resource.get("label") or resource.get("location", "")), str(resource.get("pinned_at", "")), pinned=True)
        sessions = project.get("sessions", [])
        if sessions:
            session = sessions[-1]
            title = str(session.get("important_note") or session.get("goal") or "Lanjutkan session sebelumnya")
            add_candidate(str(session.get("id", "previous-session")), "session", title, str(session.get("ended_at", "")), previous_session=True)
        return sorted(candidates, key=lambda item: (-item["score"], item["title"].casefold()))[:max(1, min(3, int(limit)))]

    def set_resurfacing_feedback(self, project_name: str, item_id: str, action: str, snooze_days: int = 1) -> None:
        project = self.get_note("project", project_name)
        feedback = project.setdefault("resurfacing_feedback", {})
        item = feedback.setdefault(str(item_id), {})
        action = str(action).casefold()
        if action == "hide":
            item["hidden"] = True
        elif action == "snooze":
            item["snoozed_until"] = datetime.fromtimestamp(time.time() + max(1, snooze_days) * 86400).strftime("%Y-%m-%d %H:%M:%S")
        elif action == "pin":
            item["pinned"] = True
        elif action == "keep":
            item["hidden"] = False
            item.pop("snoozed_until", None)
            item["frequency"] = int(item.get("frequency", 0) or 0) + 1
        self.save()

    @staticmethod
    def format_duration(seconds: int) -> str:
        seconds = max(0, int(seconds))
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours}h {minutes}m"
        if minutes:
            return f"{minutes}m {seconds}s"
        return f"{seconds}s"

    @staticmethod
    def _derived_checkbox_tasks(project: dict[str, Any]) -> list[dict[str, Any]]:
        tasks: list[dict[str, Any]] = []
        for key in ("session_content", "persistent_content", "previous_session_content"):
            content = str(project.get(key, ""))
            for number, line in enumerate(content.splitlines(), 1):
                if not CHECKBOX_OPEN_RE.match(line):
                    continue
                text = CHECKBOX_OPEN_RE.sub("", line, count=1).strip()
                tasks.append(
                    {
                        "id": f"note-{key}-{number}",
                        "text": text or "Untitled checkbox task",
                        "priority": "normal",
                        "pinned": False,
                        "completed": False,
                        "created_at": str(project.get("updated_at", "")) or now_text(),
                        "source": key,
                    }
                )
        return tasks

    @staticmethod
    def clean_name(name: str) -> str:
        return str(name).strip() or "Unknown App"

    @staticmethod
    def _new_id(prefix: str) -> str:
        return f"{prefix}-{time.time_ns()}"

    @staticmethod
    def _parse_time(value: str, fallback: datetime | None = None) -> datetime | None:
        text = str(value).strip()
        if text:
            try:
                return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                try:
                    return datetime.fromisoformat(text)
                except ValueError:
                    pass
        return datetime.now() if fallback is None else fallback

    @staticmethod
    def _title_matches(title: str, patterns: Any) -> bool:
        if not title or not isinstance(patterns, list):
            return False
        for pattern in patterns:
            pattern_text = str(pattern).strip()
            if not pattern_text:
                continue
            try:
                if re.search(pattern_text, title, re.IGNORECASE):
                    return True
            except re.error:
                if pattern_text.casefold() in title.casefold():
                    return True
        return False

    @staticmethod
    def _path_is_within(candidate: str, folder: str) -> bool:
        try:
            candidate_path = Path(candidate).expanduser().resolve(strict=False)
            folder_path = Path(folder).expanduser().resolve(strict=False)
            return candidate_path == folder_path or folder_path in candidate_path.parents
        except (OSError, RuntimeError, ValueError):
            return False

    @staticmethod
    def note_key(note_type: str, name: str) -> str:
        return f"{note_type}:{NoteStore.clean_name(name)}"

    def _iter_note_refs(self) -> list[tuple[str, str]]:
        refs = [("global", name) for name in self.data.get("global", {})]
        for project_name, project in self.data.get("projects", {}).items():
            refs.append(("project", project_name))
            for subnote_name in project.get("subnotes", {}):
                refs.append(("project_sub", self.encode_subnote_name(project_name, subnote_name)))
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
        if note_type == "apps":
            return "projects"
        if note_type not in {"global", "project"}:
            raise ValueError(f"Unknown note type: {note_type}")
        return "projects" if note_type == "project" else note_type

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
        if note_type in {"app_sub", "project_sub"}:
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
        self._rename_prefixed_references(
            "app_sub", old_app_name, "app_sub", new_app_name
        )

    def _rename_prefixed_references(
        self,
        old_type: str,
        old_parent: str,
        new_type: str,
        new_parent: str,
    ) -> None:
        old_prefix = f"{old_parent}::"
        new_prefix = f"{new_parent}::"
        for item in self.data["settings"].get("recent_notes", []):
            if item.get("type") == old_type and str(item.get("name", "")).startswith(old_prefix):
                item["type"] = new_type
                item["name"] = new_prefix + str(item["name"])[len(old_prefix):]

        for event in self.data.get("timeline", []):
            if event.get("type") == old_type and str(event.get("name", "")).startswith(old_prefix):
                event["type"] = new_type
                event["name"] = new_prefix + str(event["name"])[len(old_prefix):]

        for day_entries in self.data.get("working_time", {}).values():
            for key in list(day_entries.keys()):
                old_key_prefix = f"{old_type}:{old_prefix}"
                if key.startswith(old_key_prefix):
                    day_entries[f"{new_type}:{new_prefix}{key[len(old_key_prefix):]}"] = day_entries.pop(key)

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
            and not str(note.get("previous_session_content", "")).strip()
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

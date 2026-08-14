"""Fully local, deterministic search for ContextPad notes and project files."""

from __future__ import annotations

import os
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Any, Callable, Iterable, Iterator


@dataclass(frozen=True)
class ContextSearchResult:
    result_type: str
    title: str
    context: str
    location: str
    snippet: str
    path: str = ""
    note_type: str = ""
    note_name: str = ""


class LocalSearchEngine:
    TEXT_EXTENSIONS = {
        ".txt", ".md", ".log", ".json", ".xml", ".yaml", ".yml",
        ".py", ".js", ".ts", ".html", ".css", ".sql",
    }
    DOCUMENT_EXTENSIONS = {".docx", ".pdf", ".xlsx"}
    SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | DOCUMENT_EXTENSIONS
    SKIPPED_FOLDERS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build"}

    def __init__(self, max_matches_per_file: int = 25) -> None:
        self.max_matches_per_file = max_matches_per_file

    @staticmethod
    def make_matcher(query: str, mode: str) -> Callable[[str], bool]:
        if not str(query).strip():
            raise ValueError("Enter a search query.")
        mode = str(mode).strip().casefold().replace(" ", "_")
        if mode == "regex":
            try:
                pattern = re.compile(query)
            except re.error as error:
                raise ValueError(f"Invalid regular expression: {error}") from error
            return lambda text: pattern.search(text) is not None
        if mode == "case_sensitive":
            return lambda text: query in text
        folded = query.casefold()
        return lambda text: folded in text.casefold()

    def iter_files(self, roots: Iterable[str | Path], cancel: Event | None = None) -> Iterator[Path]:
        cancel = cancel or Event()
        seen: set[str] = set()
        for root_value in roots:
            if cancel.is_set():
                return
            root = Path(root_value).expanduser()
            if root.is_file():
                candidates = [root]
            elif root.is_dir():
                candidates = []
                for current_root, dirs, files in os.walk(root, onerror=lambda _error: None):
                    dirs[:] = [name for name in dirs if name not in self.SKIPPED_FOLDERS]
                    for filename in files:
                        candidates.append(Path(current_root, filename))
                    if cancel.is_set():
                        return
            else:
                continue
            for path in candidates:
                key = os.path.normcase(str(path.resolve(strict=False)))
                if key in seen:
                    continue
                seen.add(key)
                yield path

    def search_file(
        self,
        path: Path,
        matcher: Callable[[str], bool],
        *,
        search_name: bool,
        search_content: bool,
    ) -> Iterator[tuple[str, str, str]]:
        if search_name and matcher(path.name):
            yield "File", "Name", path.name
        if not search_content or path.suffix.casefold() not in self.SUPPORTED_EXTENSIONS:
            return
        try:
            for location, snippet in self._content_matches(path, matcher):
                yield "File Content", location, snippet
        except Exception:
            return

    def _content_matches(self, path: Path, matcher: Callable[[str], bool]) -> Iterator[tuple[str, str]]:
        extension = path.suffix.casefold()
        if extension in self.TEXT_EXTENSIONS:
            yield from self._text_matches(path, matcher)
        elif extension == ".docx":
            yield from self._docx_matches(path, matcher)
        elif extension == ".xlsx":
            yield from self._xlsx_matches(path, matcher)
        elif extension == ".pdf":
            yield from self._pdf_matches(path, matcher)

    def _text_matches(self, path: Path, matcher: Callable[[str], bool]) -> Iterator[tuple[str, str]]:
        count = 0
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for number, line in enumerate(handle, 1):
                if matcher(line):
                    yield f"Line {number}", self.clean_snippet(line)
                    count += 1
                    if count >= self.max_matches_per_file:
                        return

    def _docx_matches(self, path: Path, matcher: Callable[[str], bool]) -> Iterator[tuple[str, str]]:
        with zipfile.ZipFile(path) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
        count = 0
        for number, paragraph in enumerate(root.findall(".//{*}p"), 1):
            text = "".join(node.text or "" for node in paragraph.findall(".//{*}t"))
            if text and matcher(text):
                yield f"Paragraph {number}", self.clean_snippet(text)
                count += 1
                if count >= self.max_matches_per_file:
                    return

    def _xlsx_matches(self, path: Path, matcher: Callable[[str], bool]) -> Iterator[tuple[str, str]]:
        with zipfile.ZipFile(path) as archive:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in archive.namelist():
                shared_root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                shared = [
                    "".join(node.text or "" for node in item.findall(".//{*}t"))
                    for item in shared_root.findall(".//{*}si")
                ]
            sheets = sorted(
                name for name in archive.namelist()
                if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name)
            )
            count = 0
            for sheet_number, sheet_name in enumerate(sheets, 1):
                sheet = ET.fromstring(archive.read(sheet_name))
                for cell in sheet.findall(".//{*}c"):
                    value_node = cell.find("{*}v")
                    inline_node = cell.find(".//{*}is")
                    value = ""
                    if inline_node is not None:
                        value = "".join(node.text or "" for node in inline_node.findall(".//{*}t"))
                    elif value_node is not None and value_node.text is not None:
                        value = value_node.text
                        if cell.get("t") == "s":
                            try:
                                value = shared[int(value)]
                            except (ValueError, IndexError):
                                pass
                    if value and matcher(value):
                        yield f"Sheet {sheet_number}, {cell.get('r', 'cell')}", self.clean_snippet(value)
                        count += 1
                        if count >= self.max_matches_per_file:
                            return

    def _pdf_matches(self, path: Path, matcher: Callable[[str], bool]) -> Iterator[tuple[str, str]]:
        try:
            from pypdf import PdfReader
        except ImportError as error:
            raise ValueError("PDF support requires pypdf") from error
        count = 0
        for page_number, page in enumerate(PdfReader(str(path)).pages, 1):
            for line in (page.extract_text() or "").splitlines():
                if matcher(line):
                    yield f"Page {page_number}", self.clean_snippet(line)
                    count += 1
                    if count >= self.max_matches_per_file:
                        return

    @staticmethod
    def clean_snippet(text: str, limit: int = 240) -> str:
        clean = " ".join(str(text).strip().split())
        return clean if len(clean) <= limit else clean[: limit - 1] + "…"


class ProjectSearchService:
    """Search ContextPad's JSON model plus explicitly scoped local resources."""

    def __init__(self, store: Any, engine: LocalSearchEngine | None = None) -> None:
        self.store = store
        self.engine = engine or LocalSearchEngine()

    def search(
        self,
        query: str,
        *,
        mode: str = "case_insensitive",
        target: str = "both",
        scope: str = "current_context",
        current_context: str = "",
        custom_folder: str = "",
        cancel: Event | None = None,
    ) -> list[ContextSearchResult]:
        matcher = self.engine.make_matcher(query, mode)
        target = str(target).casefold()
        search_names = target in {"both", "name", "names"}
        search_contents = target in {"both", "content", "contents"}
        scope = str(scope).casefold()
        results: list[ContextSearchResult] = []

        contexts = self._contexts_for_scope(scope, current_context)
        if scope not in {"current_files", "custom_folder"}:
            results.extend(self._search_notes(contexts, matcher, search_names, search_contents))
            if scope in {"all", "all_contexts"}:
                results.extend(self._search_non_project_notes(matcher, search_names, search_contents))

        if scope not in {"current_notes", "notes"}:
            roots = self._roots_for_scope(scope, contexts, custom_folder)
            root_context = self._root_context_map(contexts)
            for path in self.engine.iter_files(roots, cancel):
                for result_type, location, snippet in self.engine.search_file(
                    path, matcher, search_name=search_names, search_content=search_contents
                ):
                    context = self._context_for_path(path, root_context) or (current_context if scope != "all_contexts" else "")
                    results.append(
                        ContextSearchResult(
                            result_type=result_type,
                            title=path.name,
                            context=context,
                            location=location,
                            snippet=snippet,
                            path=str(path),
                        )
                    )
        return results

    def _contexts_for_scope(self, scope: str, current_context: str) -> list[str]:
        if scope in {"all", "all_contexts"}:
            return self.store.project_contexts()
        if current_context and current_context in self.store.project_contexts():
            return [current_context]
        return []

    def _search_notes(
        self,
        contexts: list[str],
        matcher: Callable[[str], bool],
        search_names: bool,
        search_contents: bool,
    ) -> list[ContextSearchResult]:
        results: list[ContextSearchResult] = []
        for context_name in contexts:
            project = self.store.get_note("project", context_name)
            results.extend(self._search_note_record(context_name, context_name, project, matcher, search_names, search_contents, "project", context_name))
            for sub_name, note in project.get("subnotes", {}).items():
                sub_ref = self.store.encode_subnote_name(context_name, sub_name)
                results.extend(self._search_note_record(sub_name, context_name, note, matcher, search_names, search_contents, "project_sub", sub_ref))
            if search_contents:
                collections = (
                    ("Task", "tasks", "text"),
                    ("Capture", "captures", "text"),
                    ("Snippet", "saved_snippets", "text"),
                    ("Resource", "pinned_resources", "label"),
                )
                for result_type, key, text_key in collections:
                    for item in project.get(key, []):
                        text = str(item.get(text_key) or item.get("location", ""))
                        if matcher(text):
                            results.append(ContextSearchResult(result_type, text[:80], context_name, key, self.engine.clean_snippet(text), str(item.get("location", ""))))
                goal = str(project.get("goal", ""))
                if goal and matcher(goal):
                    results.append(ContextSearchResult("Goal", "Current goal", context_name, "Goal", self.engine.clean_snippet(goal)))
        return results

    def _search_non_project_notes(self, matcher: Callable[[str], bool], search_names: bool, search_contents: bool) -> list[ContextSearchResult]:
        results: list[ContextSearchResult] = []
        for name, note in self.store.data.get("global", {}).items():
            results.extend(self._search_note_record(name, "Global Notes", note, matcher, search_names, search_contents, "global", name))
        for section_name, section in self.store.data.get("sections", {}).items():
            for name, note in section.get("notes", {}).items():
                note_ref = self.store.encode_section_note_name(section_name, name)
                results.extend(self._search_note_record(name, section_name, note, matcher, search_names, search_contents, "section_note", note_ref))
        return results

    def _search_note_record(self, title: str, context: str, note: dict[str, Any], matcher: Callable[[str], bool], search_names: bool, search_contents: bool, note_type: str, note_name: str) -> list[ContextSearchResult]:
        results: list[ContextSearchResult] = []
        if search_names and matcher(title):
            results.append(ContextSearchResult("Note", title, context, "Title", title, note_type=note_type, note_name=note_name))
        if search_contents:
            for label, key in (("Session Notes", "session_content"), ("Persistent Notes", "persistent_content")):
                content = str(note.get(key, ""))
                for number, line in enumerate(content.splitlines(), 1):
                    if matcher(line):
                        results.append(ContextSearchResult("Note", title, context, f"{label}, line {number}", self.engine.clean_snippet(line), note_type=note_type, note_name=note_name))
        return results

    def _roots_for_scope(self, scope: str, contexts: list[str], custom_folder: str) -> list[str]:
        if scope == "custom_folder":
            return [custom_folder] if custom_folder else []
        roots: list[str] = []
        for context_name in contexts:
            project = self.store.get_note("project", context_name)
            roots.extend(str(path) for path in project.get("linked_folders", []))
            roots.extend(str(item.get("path", "")) for item in project.get("recent_files", []) if item.get("path"))
            roots.extend(
                str(item.get("location", "")) for item in project.get("pinned_resources", [])
                if item.get("type") in {"file", "folder"} and item.get("location")
            )
        return list(dict.fromkeys(root for root in roots if root))

    def _root_context_map(self, contexts: list[str]) -> list[tuple[Path, str]]:
        mapping: list[tuple[Path, str]] = []
        for context_name in contexts:
            project = self.store.get_note("project", context_name)
            for root in project.get("linked_folders", []):
                mapping.append((Path(root).expanduser().resolve(strict=False), context_name))
        return mapping

    @staticmethod
    def _context_for_path(path: Path, mapping: list[tuple[Path, str]]) -> str:
        resolved = path.resolve(strict=False)
        matches = [
            (len(str(root)), context)
            for root, context in mapping
            if resolved == root or root in resolved.parents
        ]
        return max(matches, default=(0, ""))[1]

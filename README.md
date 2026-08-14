# ContextPad

ContextPad is a fully local Windows project-context workspace built with PySide6. It combines Session/Persistent notes, goals, tasks, captures, resources, session history, timeline, working time, workspace restore, and traditional local search.

## Highlights

- Project Contexts with a name, description, linked applications/executables, window-title patterns, folders, notes, tasks, captures, goals, pinned/recent resources, searches, timeline, sessions, and health.
- One-time migration from legacy App Notes into Project Contexts without deleting note or sub-note data.
- Deterministic Auto Context matching: window title first, executable second, folder/path third. Ambiguous matches ask the user; detected windows never create contexts automatically.
- Resume Context card with last active time, previous session duration, last goal, recent files/searches/snippets, unfinished tasks, important note, issues, and meaningful timeline.
- Workspace Restore checklist that opens only the resources selected by the user—not the whole desktop.
- Smart Resurfacing shows at most three locally scored items. Scores and reasons are visible, with Keep Showing, Hide, Snooze, Pin, and Mark Complete controls.
- Context Health reports Active, On Track, Needs Attention, Stale, or Completed with transparent reasons and metrics.
- Meaningful Timeline records context/session changes, important files, searches, captures, tasks, goals, pins, and workspace resumes—not every save or UI click.
- Traditional local search over note titles, Session/Persistent notes, goals, tasks, captures, snippets, resources, file names, and readable file contents.
- Search modes: substring, case-insensitive, case-sensitive, regex, name-only, and content-only.
- Search scopes: current context, all contexts, current notes, current files, and custom folder.
- Readable formats: TXT, MD, LOG, JSON, XML, YAML, PY, JS, TS, HTML, CSS, SQL, DOCX, PDF, and XLSX.
- No semantic search, AI dependency, cloud service, or content upload.
- Global Notes, custom sections, attachments, clickable URLs, checkbox tasks, recent notes, and per-note working time.
- Always-on-top Overlay with Session/Persistent tabs, adjustable transparency, Add checkbox, and a configurable Windows global hotkey.
- Minimize-to-tray support. Use the tray menu to open ContextPad, show the Overlay, or exit the app completely.

Data is stored under `%LOCALAPPDATA%\ContextPad\notes.json`. Attachments and rotating runtime logs also stay in that local app-data folder.

## Install and Run

Requires Windows 10/11 and Python 3.12+.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

## Main Workflow

1. Use `Add` → `Project Context from Current Window`.
2. Review the prefilled application/executable, then add title patterns and linked folders manually.
3. Enable `Auto Context` to switch among existing contexts. ContextPad asks when multiple contexts match at the same priority.
4. Use `Context` for Resume, Tasks/Captures, Timeline, Restore, and Health.
5. Use `Search` for local note/file search. Results support Open, Reveal, Copy Path, Pin, and Save Reference.

Session notes begin empty on each launch. If a Session note contained unfinished checkbox tasks, ContextPad keeps a recoverable snapshot with Resume and Dismiss actions. Persistent notes remain until edited or deleted.

Press the normal window minimize button to hide ContextPad in the Windows system tray. Clicking or double-clicking the tray icon restores it. The window close button still exits normally.

## Tests

```powershell
$env:QT_QPA_PLATFORM='offscreen'
python -m unittest discover -s tests -v
```

Real Windows desktop validation is still important for foreground-window matching, taskbar behavior, opening resources, and the global hotkey.

## PyInstaller One-file Build

The checked-in `ContextPad.spec` includes `NotesIcon.ico`, Windows hidden imports, and `pypdf` for local PDF search:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean ContextPad.spec
```

Equivalent direct command:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --name ContextPad --icon NotesIcon.ico --add-data "NotesIcon.ico;." --hidden-import win32api --hidden-import win32con --hidden-import win32gui --hidden-import win32process --hidden-import pywintypes --hidden-import pypdf main.py
```

The executable is written to `dist\ContextPad.exe`. Packaged builds continue using `%LOCALAPPDATA%\ContextPad`, so rebuilding or replacing the executable does not erase notes.

# ContextPad

ContextPad is a Windows desktop notes app for keeping app-specific and general notes in a local JSON file. It can switch notes automatically based on the foreground application, while still allowing manual note selection when needed.

## Features

- Dark desktop interface built with PySide6.
- Local JSON storage under `%LOCALAPPDATA%\ContextPad\notes.json`.
- App Notes for manually added applications such as VSCode, Chrome, Blender, and Minecraft. Only the current detected app's note appears in the sidebar.
- Add menu for creating Global Notes, App Notes, App Sub-Notes, custom sections, and section notes.
- Add Music and Add Media support with attachment previews for audio, photos, and videos.
- Global Notes for general notes: `Today`, `Ideas`, and `Urgent`.
- Custom Global Notes, App Sub-Notes, custom sections, note renaming, note deletion, and bulk delete.
- Toggle to show or hide Global Notes without deleting them.
- Toggle for Auto Context mode.
- Active Windows app detection every second using `pywin32`.
- App Notes are added manually from the `Add` menu.
- Autosave after typing with visible save status.
- Manual note selection disables Auto Context so app detection does not immediately overwrite the selected note.
- Session and Persistent note tabs for both Global Notes and App Notes.
- Info tab with a built-in usage guide and feature summary.
- Pinned notes, favorite apps, note color strips, and per-app goals.
- Clickable checkbox rows with unfinished-task recovery for older sessions.
- Automatic URL hyperlinking in notes.
- Recent note buttons, detailed Context Timeline, and per-note working-time tracking.
- Overlay hotkey: `Ctrl+Alt+Space`.
- Hotkey Settings for changing the Overlay shortcut.
- Overlay mode with a separate always-on-top note panel and adjustable opacity.
- Right-click section headers to add notes directly.
- Drag Global Notes to reorder them.
- Browser context mode that creates browser-specific notes from the active browser window title.

## Requirements

- Windows 10 or Windows 11
- Python 3.12+

## Install

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

## Run

```powershell
python main.py
```

On first launch, ContextPad creates `notes.json` automatically under `%LOCALAPPDATA%\ContextPad`. Notes and settings are restored from that file on later launches.

During development, if an older `notes.json` exists next to the source files, ContextPad copies it into the user-data folder the first time it runs there.

## How It Works

ContextPad checks the foreground Windows app once per second. If Auto Context is enabled, it switches the editor to that app's note only when that App Note already exists.

The `App Notes` sidebar section is context-only: it shows the current detected app's note and sub-notes, not every App Note saved in `notes.json`.

Global Notes are not tied to an app. Hiding Global Notes only removes them from the sidebar; their saved content remains in the local `notes.json`.

Use the `Add` button in the sidebar to create notes. `Current Active Window` adds the current detected app, while `App From Open Windows` registers a note for another open app and also allows a custom app name. Registered App Notes appear when their matching app becomes the current detected app. Windows shell surfaces such as Search, notifications, task switching, and tray popups are filtered out.

Use `Global Note` to add a new Global Note. Use `App Sub-Note` while an App Note is selected to add a named sub-note under that app. If a Global Note is selected, `App Sub-Note` uses the current detected app. Use `Custom Section` and `Note In Custom Section` for your own sidebar groups.

Right-click `Global Notes`, `App Notes`, a visible App Note, or a custom section to add a note directly in that context.

Drag Global Notes inside the `Global Notes` section to reorder them. The order is saved locally.

Hover over a note or custom section and click the pencil button to rename it. If you clear the name and confirm, ContextPad deletes that note or custom section. The built-in `Global Notes` and `App Notes` section headers cannot be deleted.

Use `Music` or `Media` from the Add menu to attach files to the current note. Attachments are copied into ContextPad's local data folder and shown as preview rows above the editor. Photos show thumbnails, while music and videos show media preview cards. Double-click an attachment to open it. Select an attachment and press `Delete`, or click its trash button, to remove it from the note.

When you click any note manually or choose an app through `Add`, Auto Context turns off. Turn Auto Context back on when you want ContextPad to resume switching notes based on existing App Notes.

## Controls

- `Session` notes are for temporary or day-to-day work.
- `Persistent` notes are for long-lived notes that should stay attached to the app or global note.
- `Info` is a read-only in-app guide explaining common workflows and features.
- `Pin` highlights important notes and sorts pinned App Notes near the top.
- `Favorite` is available for App Notes and sorts favorite apps first.
- `Pin` changes to `Unpin`, and `Favorite` changes to `Unfavorite`, when those states are active.
- `Bulk` opens a multi-select delete dialog for notes.
- `Goal` appears above App Notes and is saved per app.
- `Add checkbox` inserts a visual checkbox row. Click the checkbox or use `Toggle checkbox` to switch it between unfinished and finished.
- URLs are detected automatically and can be clicked to open in the default browser.
- `Timeline` shows today's summary, focus time, task status, and detailed activity log.
- `Overlay` opens a compact always-on-top note panel. Use the opacity slider beside it to adjust transparency.
- `Hotkey` opens shortcut settings. The shortcut is saved locally and re-registered immediately.
- Press the configured hotkey to show ContextPad as an overlay.
- `Browser URL` creates browser-specific context notes from the active browser window title. It does not directly read raw URLs from the browser address bar.

If ContextPad opens an older Session note with unfinished checkbox items from a previous date, it shows:

```text
Last Session: X unfinished tasks found.
```

Use `Resume` to continue that session or `Dismiss` to hide the reminder.

## Packaging Later

Package ContextPad into an `.exe` with PyInstaller:

```powershell
python -m pip install pyinstaller
pyinstaller --noconfirm --windowed --name ContextPad main.py
```

The packaged app is created under `dist\ContextPad`.

For sharing with other people, prefer the folder build above. Zip the entire
`dist\ContextPad` folder and send the `.zip`. The other person should extract
the folder first, then run `ContextPad.exe` from the extracted folder.

Single-file builds can be convenient, but they are more likely to be blocked or
broken by antivirus, chat apps, and temporary download folders:

```powershell
pyinstaller --noconfirm --windowed --onefile --name ContextPad main.py
```

If a onefile build shows `Failed to load Python DLL`, do not run it directly
from WhatsApp, Discord, or a browser download preview. Save it to a normal
folder such as Downloads or Desktop, unblock it from file Properties if Windows
shows an unblock checkbox, then run it again. If it still fails, use the zipped
folder build instead.

Packaged builds save notes to `%LOCALAPPDATA%\ContextPad\notes.json`, not inside
the `.exe` folder. This avoids write errors when the app is launched from a
protected or temporary location.

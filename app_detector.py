from __future__ import annotations

import os
import sys
from pathlib import Path


PROCESS_NAME_ALIASES = {
    "applicationframehost.exe": "Windows App",
    "blender.exe": "Blender",
    "chrome.exe": "Chrome",
    "code.exe": "VSCode",
    "discord.exe": "Discord",
    "explorer.exe": "File Explorer",
    "firefox.exe": "Firefox",
    "java.exe": "Java",
    "javaw.exe": "Java",
    "msedge.exe": "Edge",
    "notepad.exe": "Notepad",
    "obs64.exe": "OBS Studio",
    "photoshop.exe": "Photoshop",
    "powerpnt.exe": "PowerPoint",
    "pycharm64.exe": "PyCharm",
    "slack.exe": "Slack",
    "steam.exe": "Steam",
    "teams.exe": "Microsoft Teams",
    "winword.exe": "Word",
}


TITLE_HINTS = {
    "minecraft": "Minecraft",
    "visual studio code": "VSCode",
    "blender": "Blender",
    "google chrome": "Chrome",
}


IGNORED_WINDOW_TITLES = {
    "new notification",
    "ptoytrayiconwindow",
    "search",
    "system tray overflow window.",
    "system tray overflow window",
    "task switching",
    "unknown app",
}


IGNORED_PROCESS_NAMES = {
    "contextpad.exe",
    "searchapp.exe",
    "searchhost.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "systemsettings.exe",
    "textinputhost.exe",
}


class ActiveAppDetector:
    """Detects the active Windows app using pywin32, with graceful fallbacks."""

    def __init__(self) -> None:
        self.own_pid = os.getpid()
        self.last_external_app = "Unknown App"
        self.last_external_context = {
            "application": "Unknown App",
            "executable": "",
            "title": "",
            "process_path": "",
            "current_path": "",
            "pid": 0,
        }

    def active_app_name(self) -> str:
        return str(self.active_window_context().get("application", "Unknown App"))

    def active_window_context(self) -> dict[str, object]:
        """Return structured foreground-window data for deterministic matching."""
        if sys.platform != "win32":
            return dict(self.last_external_context)

        try:
            import win32api
            import win32con
            import win32gui
            import win32process
        except ImportError:
            return dict(self.last_external_context)

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return dict(self.last_external_context)

        title = win32gui.GetWindowText(hwnd).strip()
        if self._is_ignored_title(title):
            return dict(self.last_external_context)

        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
        except Exception:
            application = self._name_from_title(title) or "Unknown App"
            return {
                "application": application,
                "executable": "",
                "title": title,
                "process_path": "",
                "current_path": "",
                "pid": 0,
            }

        # When the user is typing in ContextPad, keep showing the last external
        # app instead of creating a note for ContextPad itself.
        if pid == self.own_pid:
            return dict(self.last_external_context)

        process_name = ""
        process_path = ""
        handle = None
        try:
            access = win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ
            handle = win32api.OpenProcess(access, False, pid)
            process_path = win32process.GetModuleFileNameEx(handle, 0)
            process_name = Path(process_path).name
        except Exception:
            process_name = ""
        finally:
            if handle is not None:
                try:
                    win32api.CloseHandle(handle)
                except Exception:
                    pass

        readable_name = self._readable_name(process_name, title)
        if self._is_ignored_app_name(readable_name):
            return dict(self.last_external_context)
        self.last_external_app = readable_name or "Unknown App"
        current_path = self._path_from_window_title(title, process_name)
        self.last_external_context = {
            "application": self.last_external_app,
            "executable": process_name,
            "title": title,
            "process_path": process_path,
            "current_path": current_path,
            "pid": int(pid),
        }
        return dict(self.last_external_context)

    def active_browser_context_name(self) -> str:
        """Return a more specific browser context based on the foreground title."""
        if sys.platform != "win32":
            return self.active_app_name()

        try:
            import win32api
            import win32con
            import win32gui
            import win32process
        except ImportError:
            return self.active_app_name()

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return self.active_app_name()

        title = win32gui.GetWindowText(hwnd).strip()
        if self._is_ignored_title(title):
            return self.active_app_name()
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
        except Exception:
            return self.active_app_name()

        if pid == self.own_pid:
            return self.last_external_app

        process_name = ""
        handle = None
        try:
            access = win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ
            handle = win32api.OpenProcess(access, False, pid)
            process_path = win32process.GetModuleFileNameEx(handle, 0)
            process_name = Path(process_path).name.lower()
        except Exception:
            process_name = ""
        finally:
            if handle is not None:
                try:
                    win32api.CloseHandle(handle)
                except Exception:
                    pass

        browser_name = {
            "chrome.exe": "Chrome",
            "msedge.exe": "Edge",
            "firefox.exe": "Firefox",
        }.get(process_name)
        if not browser_name:
            return self.active_app_name()

        page = self._clean_browser_title(title, browser_name)
        context_name = f"{browser_name}: {page}" if page else browser_name
        self.last_external_app = context_name
        return context_name

    def available_app_names(self, include_common: bool = True) -> list[str]:
        """Return readable names for visible open windows."""
        names = set()
        if include_common:
            names.update(
                {
                    "Blender",
                    "Chrome",
                    "Edge",
                    "File Explorer",
                    "Firefox",
                    "Minecraft",
                    "Notepad",
                    "OBS Studio",
                    "VSCode",
                }
            )

        if sys.platform != "win32":
            return sorted(names, key=str.casefold)

        try:
            import win32api
            import win32con
            import win32gui
            import win32process
        except ImportError:
            return sorted(names, key=str.casefold)

        def collect_window(hwnd: int, _: object) -> bool:
            if not win32gui.IsWindowVisible(hwnd):
                return True

            title = win32gui.GetWindowText(hwnd).strip()
            if not title or self._is_ignored_title(title):
                return True

            try:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
            except Exception:
                pid = 0

            if pid == self.own_pid:
                return True

            process_name = ""
            handle = None
            try:
                access = win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ
                handle = win32api.OpenProcess(access, False, pid)
                process_path = win32process.GetModuleFileNameEx(handle, 0)
                process_name = Path(process_path).name
            except Exception:
                process_name = ""
            finally:
                if handle is not None:
                    try:
                        win32api.CloseHandle(handle)
                    except Exception:
                        pass

            readable_name = self._readable_name(process_name, title)
            if readable_name and not self._is_ignored_app_name(readable_name):
                names.add(readable_name)
            return True

        try:
            win32gui.EnumWindows(collect_window, None)
        except Exception:
            pass

        return sorted(names, key=str.casefold)

    def _readable_name(self, process_name: str, title: str) -> str:
        hinted = self._name_from_title(title)
        if hinted:
            return hinted

        normalized_process = process_name.lower()
        if normalized_process in IGNORED_PROCESS_NAMES:
            return ""
        if normalized_process in PROCESS_NAME_ALIASES:
            return PROCESS_NAME_ALIASES[normalized_process]

        if process_name:
            stem = Path(process_name).stem.replace("_", " ").replace("-", " ").strip()
            if stem:
                return " ".join(part.capitalize() for part in stem.split())

        return self._name_from_title(title) or "Unknown App"

    @staticmethod
    def _name_from_title(title: str) -> str:
        lower_title = title.lower()
        for hint, readable_name in TITLE_HINTS.items():
            if hint in lower_title:
                return readable_name

        if not title:
            return ""

        # Many apps put the document first and the app name after a separator.
        for separator in (" - ", " | ", " -- "):
            if separator in title:
                candidate = title.rsplit(separator, 1)[-1].strip()
                if candidate:
                    return candidate[:48]

        return title[:48]

    @staticmethod
    def _clean_browser_title(title: str, browser_name: str) -> str:
        if not title:
            return ""

        suffixes = (
            f" - {browser_name}",
            " - Google Chrome",
            " - Microsoft Edge",
            " - Mozilla Firefox",
        )
        page = title
        for suffix in suffixes:
            if page.endswith(suffix):
                page = page[: -len(suffix)].strip()
                break

        return page[:56]

    @staticmethod
    def _path_from_window_title(title: str, process_name: str) -> str:
        """Use a title path only when Windows exposes an unambiguous absolute path."""
        candidates = [title.strip()]
        for separator in (" - ", " | "):
            if separator in title:
                candidates.extend(part.strip() for part in title.split(separator))
        for candidate in candidates:
            if len(candidate) < 3 or candidate[1:3] != ":\\":
                continue
            try:
                path = Path(candidate)
                if path.exists():
                    return str(path)
            except OSError:
                continue
        return ""

    @staticmethod
    def _is_ignored_title(title: str) -> bool:
        normalized = title.strip().lower()
        return normalized in IGNORED_WINDOW_TITLES or normalized.startswith("new notification")

    @staticmethod
    def _is_ignored_app_name(name: str) -> bool:
        normalized = name.strip().lower()
        return not normalized or normalized in IGNORED_WINDOW_TITLES

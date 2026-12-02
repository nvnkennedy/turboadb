"""The "adb & scrcpy" window: the one place the window shows and updates the
tools it drives.

For adb and scrcpy: the copy in use (its path, where it came from, the
release it reports), the newest release and the state, every other copy on
the PC, the running adb server; Update (or Reinstall) for each, Update all,
a progress bar and the real error under its tool.  The automatic update (once
a day) is turned on and off here, and "Check now" asks Google and scrcpy's
GitHub releases at once.  Everything comes from ``toolsdl`` (``tools_report``,
``check_tool``, ``update_tool``), the same as ``turboadb tools status`` and
``turboadb update``; nothing here stops the adb server.
"""

from __future__ import annotations

import os
import time

from PyQt5.QtCore import QThread, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QFontMetrics
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import settings as settings_mod
from . import theme
from .icons import icon
from .qtutil import FunctionThread, park_thread, thread_running

TOOLS = ("adb", "scrcpy")
# The state pill of a tool: text and colour (statePill's state property).
_STATE = {
    "up-to-date": ("up to date", "ok"),
    "update-available": ("{latest} is out", "warn"),
    "older-in-use": ("an older copy runs", "warn"),
    "not-found": ("not found", "error"),
    "unknown": ("newest not checked yet", ""),
    "not-downloadable": ("not downloaded here", ""),
}


def _when(epoch) -> str:
    if not isinstance(epoch, (int, float)) or epoch <= 0:
        return "not yet"
    if time.strftime("%Y-%m-%d", time.localtime(epoch)) == time.strftime("%Y-%m-%d"):
        return "today " + time.strftime("%H:%M", time.localtime(epoch))
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(epoch))


class _UpdateThread(QThread):
    """Brings *tools* to their newest releases (``toolsdl.update_tool``),
    one after another; *force* installs again even when current."""

    progress = pyqtSignal(str, int)
    result = pyqtSignal(dict)
    report = pyqtSignal(dict)

    def __init__(self, tools, force=False):
        super().__init__()
        self.tools, self.force = list(tools), force

    def run(self):
        from ..toolsdl import record_update_results, tools_report, update_tool

        results = {}
        for tool in self.tools:
            try:
                result = update_tool(tool, force=self.force,
                                     on_progress=lambda p, t=tool: self.progress.emit(t, int(p)))
            except Exception as exc:  # update_tool never raises; an import could
                result = {"tool": tool, "state": "failed", "updated": False, "error": str(exc)}
            results[tool] = result
            self.result.emit(result)
        record_update_results(results, full=set(self.tools) == set(TOOLS))
        try:
            self.report.emit(tools_report())
        except Exception:
            pass


class _ToolCard(QFrame):
    """One tool: its state, the copy in use, other copies, its button,
    progress and error."""

    def __init__(self, tool: str, owner: "ToolsWindow"):
        super().__init__()
        self.tool = tool
        self.owner = owner
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(4)
        head = QHBoxLayout()
        self.title = QLabel(tool)
        self.title.setObjectName("cardTitle")
        self.pill = QLabel("")
        self.pill.setObjectName("statePill")
        self.button = QPushButton("Update")
        self.button.clicked.connect(lambda: owner.update_tools([tool], force=self._reinstall))
        self._reinstall = False
        head.addWidget(self.title)
        head.addWidget(self.pill)
        head.addStretch(1)
        head.addWidget(self.button)
        v.addLayout(head)
        self.lines = QLabel("")
        self.lines.setObjectName("mutedHint")
        self.lines.setTextFormat(Qt.RichText)
        self.lines.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lines.setWordWrap(True)
        v.addWidget(self.lines)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(True)
        self.bar.hide()
        v.addWidget(self.bar)
        self.error = QLabel("")
        self.error.setWordWrap(True)
        self.error.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.error.setStyleSheet(f"color: {theme.DANGER};")
        self.error.hide()
        v.addWidget(self.error)

    def _short(self, path: str, width: int = 520) -> str:
        metrics = QFontMetrics(self.lines.font())
        return metrics.elidedText(path or "", Qt.ElideMiddle, width)

    def show_report(self, r: dict, server: dict | None) -> None:
        import html

        state = r.get("state") or "unknown"
        text, tone = _STATE.get(state, (state, ""))
        version = r.get("version") or "(release unknown)"
        self.title.setText(f"{self.tool}  {version}" if r.get("path") else self.tool)
        self.pill.setText(text.format(latest=r.get("latest") or "?"))
        self.pill.setProperty("state", tone)
        self.pill.style().unpolish(self.pill)
        self.pill.style().polish(self.pill)
        self._reinstall = state == "up-to-date"
        self.button.setText("Reinstall" if self._reinstall else "Update")
        self.button.setEnabled(bool(r.get("downloadable")) and not self.owner.busy)
        rows = []
        if r.get("path"):
            rows.append(("in use", f'<span title="{html.escape(r["path"])}">'
                                   f"{html.escape(self._short(r['path']))}</span>"))
            rows.append(("from", html.escape(r.get("source_text") or "")))
        elif r.get("error"):
            rows.append(("in use", html.escape(r["error"])))
        if r.get("latest"):
            rows.append(("newest", html.escape(r["latest"])))
        elif r.get("latest_error"):
            rows.append(("newest", html.escape(f"not known: {r['latest_error']}")))
        if server is not None:
            if server.get("running"):
                what = f"adb {server['version']}" if server.get("version") else "adb"
                same = ("this adb" if server.get("same_as_adb") or not server.get("executable")
                        else "another copy: it uses the one above from its next start")
                rows.append(("server", html.escape(f"port {server['port']} runs {what} ({same})")))
            else:
                rows.append(("server", html.escape(f"not running on port {server['port']}")))
        if r.get("note"):
            rows.append(("note", html.escape(r["note"])))
        if state == "older-in-use":
            rows.append(("note", html.escape(
                "it runs because it is set on purpose (Settings > Tools with \"Use exactly "
                "this copy\", or TURBOADB_" + self.tool.upper() + "); untick or clear it to "
                "run the newest")))
        for other in r.get("others") or []:
            relation = {"older": "older, not used", "same": "same release, not used",
                        "newer": "newer, not used"}.get(other.get("relation"), "not used")
            rows.append(("other", f'{html.escape(other.get("version") or "?")} &nbsp;'
                                  f'<span title="{html.escape(other["path"])}">'
                                  f'{html.escape(self._short(other["path"], 420))}</span>'
                                  f" &nbsp;({html.escape(other.get('source_text') or '')}, {relation})"))
        self.lines.setText("<br>".join(
            f"<b>{label}</b> &nbsp; {value}" for label, value in rows) or "")

    def show_progress(self, percent: int) -> None:
        self.bar.show()
        self.error.hide()
        if percent >= 100:
            self.bar.setRange(0, 0)  # installing: no percentage
            self.bar.setFormat("installing…")
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(percent)
            self.bar.setFormat(f"%p %  downloading {'platform-tools from Google' if self.tool == 'adb' else 'from scrcpy GitHub releases'}")

    def show_result(self, result: dict) -> None:
        self.bar.hide()
        self.bar.setRange(0, 100)
        state = result.get("state")
        if state in ("failed", "unknown", "busy"):
            self.error.setText(f"✖ not updated: {result.get('error')}. The copy in use still works.")
            self.error.show()
        elif state in ("updated", "up-to-date") and result.get("note"):
            # updated, but not from where it usually comes (GitHub said no: winget)
            self.error.setText(f"✔ {result['note']}")
            self.error.show()
        elif state == "updated":
            self.error.hide()
        elif state == "not-downloadable":
            self.error.setText(result.get("error") or "")
            self.error.show()


class ToolsWindow(QDialog):
    """See the module.  One per main window (``MainWindow.open_tools_window``)."""

    def __init__(self, parent=None, log=None):
        super().__init__(parent)
        self.setWindowTitle("adb & scrcpy — TurboADB")
        self.setWindowIcon(icon("wrench", "amber"))
        self.resize(760, 520)
        self._log = log
        self._jobs = []
        self._update = None
        self.busy = False
        self.report = None
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 0)
        v.setSpacing(10)

        top = QHBoxLayout()
        self.auto = QCheckBox("Keep adb and scrcpy at their newest release (once a day)")
        self.auto.setChecked(bool(settings_mod.get("auto_update_tools", True)))
        self.auto.toggled.connect(self._auto_toggled)
        self.last = QLabel("")
        self.last.setObjectName("mutedHint")
        self.btn_check = QPushButton("Check now")
        self.btn_check.setIcon(icon("refresh", "green"))
        self.btn_check.clicked.connect(self.check_now)
        top.addWidget(self.auto, 1)
        top.addWidget(self.last)
        top.addWidget(self.btn_check)
        v.addLayout(top)
        hint = QLabel("From Google (platform-tools) and scrcpy's GitHub releases into TurboADB's "
                      "tools folder, checksums checked. Updating never stops the adb server: the "
                      "device tabs carry on. The newest copy found is the one that runs.")
        hint.setObjectName("settingsHint")
        hint.setWordWrap(True)
        v.addWidget(hint)

        self.cards = {tool: _ToolCard(tool, self) for tool in TOOLS}
        for card in self.cards.values():
            v.addWidget(card)
        v.addStretch(1)

        footer = QWidget()
        footer.setObjectName("dialogFooter")
        f = QHBoxLayout(footer)
        f.setContentsMargins(12, 8, 12, 8)
        self.btn_all = QPushButton("Update all")
        self.btn_all.setIcon(icon("download", "blue"))
        self.btn_all.clicked.connect(lambda: self.update_tools(self._outdated() or list(TOOLS)))
        btn_folder = QPushButton("Open tools folder")
        btn_folder.setIcon(icon("folder", "blue"))
        btn_folder.clicked.connect(self._open_folder)
        btn_copy = QPushButton("Copy details")
        btn_copy.clicked.connect(self._copy_details)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        for widget in (self.btn_all, btn_folder, btn_copy):
            f.addWidget(widget)
        f.addStretch(1)
        f.addWidget(btn_close)
        v.addWidget(footer)
        self.refresh()

    # -- reading ---------------------------------------------------------------
    def refresh(self, check: bool = False, then_update: bool = False) -> None:
        """Read what runs (and with *check*, the newest releases now); with
        *then_update*, update what is outdated afterwards."""

        def work():
            from ..toolsdl import check_tool, record_update_results, tools_report

            if check:
                record_update_results({tool: check_tool(tool) for tool in TOOLS}, full=False)
            return tools_report()

        self.last.setText("checking…" if check else "reading…")
        self.btn_check.setEnabled(False)
        job = FunctionThread(work)
        job.done.connect(lambda report: self._got_report(report, then_update))
        job.fail.connect(self._report_failed)
        self._jobs.append(job)
        park_thread(job)
        job.start()

    def check_now(self) -> None:
        self.refresh(check=True)

    def _got_report(self, report: dict, then_update: bool = False) -> None:
        try:
            self.show_report(report)
            if then_update:
                outdated = self._outdated()
                if outdated:
                    self.update_tools(outdated)
        except RuntimeError:  # the window closed meanwhile
            pass

    def _report_failed(self, message: str) -> None:
        try:
            self.last.setText(f"could not read: {message}")
            self.btn_check.setEnabled(True)
        except RuntimeError:
            pass

    def show_report(self, report: dict) -> None:
        self.report = report
        auto = report.get("auto_update") or {}
        if auto.get("enabled"):
            self.last.setText(f"Last check: {_when(auto.get('last_check'))}")
        else:
            self.last.setText(f"Automatic updates off ({auto.get('why_off')})")
        self.btn_check.setEnabled(not self.busy)
        for tool, card in self.cards.items():
            card.show_report(report.get(tool) or {}, report.get("adb_server") if tool == "adb" else None)
        self.btn_all.setEnabled(not self.busy and any(
            (report.get(t) or {}).get("downloadable") for t in TOOLS))

    def _outdated(self) -> list:
        report = self.report or {}
        return [t for t in TOOLS if (report.get(t) or {}).get("state") in ("update-available",
                                                                           "not-found")]

    # -- updating --------------------------------------------------------------
    def update_tools(self, tools, force: bool = False) -> None:
        if self.busy or not tools:
            return
        self.busy = True
        for widget in [self.btn_all, self.btn_check] + [c.button for c in self.cards.values()]:
            widget.setEnabled(False)
        thread = _UpdateThread(tools, force=force)
        thread.progress.connect(self._progress)
        thread.result.connect(self._result)
        thread.report.connect(self._updated)
        thread.finished.connect(self._update_finished)
        self._update = thread
        park_thread(thread)
        thread.start()

    def _progress(self, tool: str, percent: int) -> None:
        try:
            self.cards[tool].show_progress(percent)
        except RuntimeError:
            pass

    def _result(self, result: dict) -> None:
        from ..toolsdl import describe_update

        try:
            self.cards[result["tool"]].show_result(result)
        except (RuntimeError, KeyError):
            pass
        level, text = describe_update(result)
        if level and callable(self._log):
            try:
                self._log(f"[{level}] {text}")
                if result.get("tool") == "adb" and result.get("updated"):
                    self._log("[INFO] the adb server keeps running on its adb until its next "
                              "start; every new adb command uses the new one")
            except RuntimeError:
                pass

    def _updated(self, report: dict) -> None:
        try:
            self.busy = False
            self.show_report(report)
        except RuntimeError:
            pass

    def _update_finished(self) -> None:
        try:
            if self.busy:  # no report came (it failed)
                self.busy = False
                self.refresh()
        except RuntimeError:
            pass

    @property
    def updating(self) -> bool:
        return thread_running(self._update)

    # -- the rest --------------------------------------------------------------
    def _auto_toggled(self, on: bool) -> None:
        try:
            settings_mod.update({"auto_update_tools": bool(on)})
        except (OSError, ValueError):
            pass
        self.refresh()

    def _open_folder(self) -> None:
        from ..toolsdl import tools_dir

        folder = tools_dir()
        os.makedirs(folder, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def details_text(self) -> str:
        if not self.report:
            return ""
        from ..cli import _tools_status_text

        return _tools_status_text(self.report)

    def _copy_details(self) -> None:
        QApplication.clipboard().setText(self.details_text())

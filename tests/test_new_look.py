"""7.x's layout in the window: the menu bar and the toolbar on rows of their own,
the session tree (folders, Recent) that folds to the rail while a device tab
is open, device tabs with their kind and state, the F11 work area, and the
6.x part names a host program uses (``ribbon``, ``sidebar``) beside the new
ones (``toolbar``, ``tree``).  Headless; no adb, device or network."""

import json

import pytest

pytest.importorskip("PyQt5")

from PyQt5.QtCore import QThread, Qt, pyqtSignal  # noqa: E402

import turboadb.gui.main_window as mw  # noqa: E402
from turboadb.devices import Device  # noqa: E402
from turboadb.gui import embedding, icons, theme  # noqa: E402
from turboadb.gui.qtutil import BRANCH_OPEN, INDENT  # noqa: E402


class _Quiet(QThread):
    result = pyqtSignal(list)
    failed = pyqtSignal(str)
    ready = pyqtSignal(bool, str)
    note = pyqtSignal(str)

    def __init__(self, *a, **k):
        super().__init__()

    def stop(self):
        pass

    def run(self):
        pass


def _stand_in_tab_class():
    from PyQt5.QtWidgets import QWidget

    class Tab(QWidget):
        log = pyqtSignal(str)
        trace = pyqtSignal(str)
        title_changed = pyqtSignal(str)
        screen_active = pyqtSignal(bool)
        connected = pyqtSignal()
        terminal_session_requested = pyqtSignal()
        kind_changed = pyqtSignal(str)
        state_changed = pyqtSignal(str)

        def __init__(self, session, parent=None, *, terminal_only=False):
            super().__init__(parent)
            self.session = session
            self._terminal_only = terminal_only
            self.handler = None

        def start_connect(self):
            pass

        def close_session(self):
            pass

        def set_workspace_active(self, _active):
            pass

    return Tab


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for name in ("_DeviceTracker", "_DevicesPoll", "_AdbInitThread"):
        monkeypatch.setattr(mw, name, _Quiet)
    for name in ("_check_tools", "_ensure_shortcuts", "_quiet_update_check",
                 "_auto_update_tools", "_download_adb_first", "_begin_adb_startup"):
        monkeypatch.setattr(mw.MainWindow, name, lambda self, *a, **k: None)
    monkeypatch.setattr(mw, "DeviceTab", _stand_in_tab_class())
    monkeypatch.setattr(mw, "user_path", lambda name: str(tmp_path / name))
    monkeypatch.setattr(mw.settings_mod, "update", lambda changes: None)
    pinned = {"tree_pinned": False}
    real_get = mw.settings_mod.get
    monkeypatch.setattr(mw.settings_mod, "get",
                        lambda key, default=None: pinned[key] if key in pinned
                        else real_get(key, default))
    monkeypatch.setattr(mw.MainWindow, "_log", lambda self, text: None)
    win = mw.MainWindow()
    win._pinned = pinned
    win.resize(1366, 768)
    win.show()
    qapp.processEvents()
    yield win
    win.close()
    win.deleteLater()


# ---- the parts a host program shows and hides ---------------------------------------
def test_the_new_part_names_are_aliases_of_the_old_ones(window):
    assert embedding.PART_ALIASES == {"toolbar": "ribbon", "tree": "sidebar"}
    assert set(embedding.HIDE_PARTS) >= {"menubar", "ribbon", "sidebar", "statusbar", "log",
                                         "toolbar", "tree"}
    parts = window.set_ui_parts(toolbar=False)
    assert window._ribbon.isHidden() and parts["ribbon"] is False and parts["toolbar"] is False
    parts = window.set_ui_parts(ribbon=True, tree=False)
    assert not window._ribbon.isHidden() and parts["toolbar"] is True
    assert window._sidebar_dock.isHidden() and parts["sidebar"] is False and parts["tree"] is False
    parts = window.set_ui_parts(sidebar=True)
    assert parts["tree"] is True and not window._sidebar_dock.isHidden()
    with pytest.raises(ValueError):
        window.set_ui_parts(taskbar=False)


def test_the_menu_bar_and_the_toolbar_have_rows_of_their_own(window):
    """7.1.0: a full menu bar, the toolbar on the row under it (7.0.0 put both
    in one thin row)."""
    assert window.menuWidget() is window.menuBar()
    assert window.toolBarArea(window._ribbon) == Qt.TopToolBarArea
    assert window.menuBar().height() >= 24
    assert window._ribbon.height() <= 44
    assert window._ribbon.geometry().top() >= window.menuBar().geometry().bottom()
    # a host that hides only the menu bar keeps the toolbar
    window.set_ui_parts(menubar=False)
    assert window.menuBar().isHidden() and not window._ribbon.isHidden()
    window.set_ui_parts(menubar=True, ribbon=False)
    assert not window.menuBar().isHidden() and window._ribbon.isHidden()
    window.set_ui_parts(ribbon=True)


def test_the_toolbar_keeps_the_ribbons_menus_and_adds_one_click_actions(window):
    texts = [b.text() for b in window._toolbar_labelled]
    assert texts[:2] == ["Connect ▾", "New target"]  # Connect starts the toolbar
    for name in ("Discover", "Pair", "Run on all", "ADB server ▾", "Tools ▾"):
        assert name in texts
    assert [a.text() for a in window._dev_btn.menu().actions() if a.text()][:2] == [
        "Connect to a device…", "Save a target (without connecting)…"]
    window.resize(1000, 700)  # narrower than the labels need: icons only
    assert all(b.toolButtonStyle() == Qt.ToolButtonIconOnly for b in window._toolbar_labelled)


# ---- the session tree ------------------------------------------------------------------
def test_opening_a_device_folds_the_tree_and_closing_the_last_brings_it_back(window, qapp):
    assert not window._sidebar_dock.isHidden()
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    qapp.processEvents()
    assert window._sidebar_dock.isHidden() and not window._sidebar_handle.isHidden()
    window._close_tab(window.tabs.indexOf(window.tabs.widget(0)))
    qapp.processEvents()
    assert not window._sidebar_dock.isHidden() and window._sidebar_handle.isHidden()


def test_a_pinned_tree_stays_open(window, qapp):
    window._pinned["tree_pinned"] = True
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    qapp.processEvents()
    assert not window._sidebar_dock.isHidden()


def test_the_rail_lists_the_connected_devices(window, qapp):
    opened = []
    window.open_live_device = opened.append
    window._sidebar_handle.device_clicked.disconnect()
    window._sidebar_handle.device_clicked.connect(window.open_live_device)
    window._on_devices([Device(serial="R58M123", state="device", model="Pixel"),
                        Device(serial="HU77", state="unauthorized", model="HU")])
    buttons = window._sidebar_handle._device_buttons
    assert len(buttons) == 2
    buttons[1].click()
    assert opened == ["HU77"]
    assert window._sidebar_handle.width() == 26  # as wide as 6.8.0's handle


def test_saved_targets_in_folders(window, qapp):
    store = window.store
    store.save({"name": "Bench HU", "type": "network", "host": "192.168.1.50", "port": 5555})
    store.save({"name": "Phone", "type": "usb", "serial": "AAAA"})
    store.set_folder("Bench HU", "Bench")
    assert store.get("Bench HU")["folder"] == "Bench" and "folder" not in store.get("Phone")
    window.refresh_sessions()
    rows = [(window.session_list.item(i).text(), window.session_list.item(i).data(mw.FOLDER_NAME))
            for i in range(window.session_list.count())]
    assert rows == [("Bench", "Bench"), ("Bench HU", None), ("Phone", None)]
    head = window.session_list.item(0)
    assert head.data(BRANCH_OPEN) is True and head.data(INDENT) == mw._TREE_INDENT
    assert window.session_list.item(1).data(INDENT) == 2 * mw._TREE_INDENT
    # a click closes the folder, another opens it
    window._session_clicked(head)
    assert window.session_list.item(1).isHidden() and head.data(BRANCH_OPEN) is False
    window._session_clicked(head)
    assert not window.session_list.item(1).isHidden()
    # the filter finds a target inside a closed folder, and shows its folder
    window._session_clicked(head)
    window._filter_sessions("192.168")
    assert not head.isHidden() and not window.session_list.item(1).isHidden()
    assert window.session_list.item(2).isHidden()
    # Enter opens the first target, never a folder
    opened = []
    window._open_session = lambda s, name: opened.append(name)
    window.quick.setText("192.168")
    window._quick_enter()
    assert opened == ["Bench HU"]
    # renaming and removing a folder keep its targets
    store.rename_folder("Bench", "Lab")
    assert store.get("Bench HU")["folder"] == "Lab"
    store.rename_folder("Lab", "")
    assert "folder" not in store.get("Bench HU") and len(store.sessions) == 2


def test_a_folder_survives_normalising_export_and_import(tmp_path):
    from turboadb.gui.sessions import normalize_session

    assert normalize_session({"name": "A", "serial": "1", "folder": " Bench "})["folder"] == "Bench"
    assert "folder" not in normalize_session({"name": "A", "serial": "1", "folder": ""})
    with pytest.raises(ValueError):
        normalize_session({"name": "A", "serial": "1", "folder": 5})


def test_recent_sessions(window, qapp, tmp_path):
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel",
                           terminal_only=True)
    window._add_device_tab({"name": "Bench", "type": "network", "host": "10.0.0.2",
                            "port": 5555}, "Bench")
    saved = json.loads((tmp_path / "recent-sessions.json").read_text(encoding="utf-8"))
    assert [(e["name"], e["terminal"]) for e in saved] == [
        ("Bench", False), ("Pixel", True), ("Pixel", False)]
    assert window.recent_list.count() == 3 and not window._recent_card.isHidden()
    assert window.recent_list.item(1).text() == "Pixel · Terminal"
    # opening it again puts it first, once
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    names = [window.recent_list.item(i).text() for i in range(window.recent_list.count())]
    assert names == ["Pixel", "Bench", "Pixel · Terminal"]
    opened = []
    window._open_session = lambda s, name: opened.append((s["serial"], name))
    window._open_recent(window.recent_list.item(0))
    assert opened == [("S1", "Pixel")]


# ---- device tabs ------------------------------------------------------------------------
def test_a_device_tab_shows_its_kind_and_state(window, qapp, tmp_path):
    window._add_device_tab({"name": "HU", "type": "usb", "serial": "HU77"}, "HU")
    tab = window.tabs.widget(0)
    assert tab._tab_kind == "phone" and tab._tab_state == "warn"
    assert window.tabs.tab_tone(tab) == "green"
    tab.kind_changed.emit("car")
    tab.state_changed.emit("ok")
    assert tab._tab_kind == "car" and tab._tab_state == "ok"
    assert window.tabs.tab_tone(tab) == "pink"
    # remembered: the next tab of this device is a car at once
    kinds = json.loads((tmp_path / "device-kinds.json").read_text(encoding="utf-8"))
    assert kinds == {"HU77": "car"}
    window._add_device_tab({"name": "HU", "type": "usb", "serial": "HU77"}, "HU (2)")
    assert window.tabs.widget(1)._tab_kind == "car"


def test_the_device_icon_draws_its_state_dot_in_the_themes_colour(qapp):
    try:
        for name in ("dark", "light"):
            theme.apply_to_app(qapp, name)
            image = icons.device_icon("car", "ok").pixmap(16, 16).toImage()
            assert image.pixelColor(13, 13).name() == theme.palette(name)["ok_text"]
            image = icons.device_icon("car", "warn").pixmap(16, 16).toImage()
            assert image.pixelColor(13, 13).name() == theme.palette(name)["warn_text"]
    finally:
        theme.apply_to_app(qapp, "dark")
    assert icons.device_kind("automotive") == "car"
    assert icons.device_kind("tablet") == "tablet"
    assert icons.device_kind("tv,nosdcard") == "tv"
    assert icons.device_kind("nosdcard", "emulator-5554") == "emulator"
    assert icons.device_kind("default", "R58M123") == "phone"


def test_icons_are_two_tone():
    assert 'fill-opacity="0.3"' in icons.svg("smartphone", "#ffffff")
    assert 'fill-opacity="0.3"' in icons.svg("terminal", "#ffffff")
    # a shape with its own fill keeps it
    assert icons.svg("record", "#ffffff").count('fill="#ffffff"') >= 1


# ---- the F11 work area ---------------------------------------------------------------------
def test_the_work_area_hides_everything_but_the_tabs_and_brings_it_back(window, qapp):
    window._add_device_tab({"name": "Pixel", "type": "usb", "serial": "S1"}, "Pixel")
    before = window.ui_parts()
    window.toggle_work_area()
    assert window.menuBar().isHidden() and window._ribbon.isHidden()
    assert window.statusBar().isHidden()
    assert window._sidebar_dock.isHidden() and window._sidebar_handle.isHidden()
    assert window._work_button.isChecked()
    window.toggle_work_area()
    assert window.ui_parts() == before and not window._work_button.isChecked()
    assert not window._sidebar_handle.isHidden()  # the tree was folded: the rail is back


def test_a_host_asking_for_parts_leaves_the_work_area(window, qapp):
    window.toggle_work_area(True)
    parts = window.set_ui_parts(statusbar=False)
    assert window._work_area_saved is None and parts["statusbar"] is False
    assert not window.menuBar().isHidden() and not window._ribbon.isHidden()


def test_split_view_gives_device_control_the_width_it_needs(qapp):
    """7.1.0: in a split, Device Control's pane gets the width its screen and
    controls need when the pane beside it keeps 300 px; else it stays even."""
    import types

    from PyQt5.QtWidgets import QWidget
    from turboadb.gui.device_tab import DeviceTab

    tab = DeviceTab({"name": "mock", "serial": "123"})
    try:
        tab.resize(1300, 800)
        tab.show()
        qapp.processEvents()
        pages = {key: QWidget() for key in ("shell", "logcat", "files", "controls")}
        tab.handler = object()
        tab._subtabs = dict(pages)
        for key, label in (("shell", "Terminal"), ("logcat", "Logcat"), ("files", "Files"),
                           ("controls", "Device Control")):
            tab._add_subtab(pages[key], "", label)
        tab._control_view = types.SimpleNamespace(needed_width=lambda: 760)
        tab._activate_split(["shell", "controls"], Qt.Horizontal)
        tab._even_split_sizes()
        qapp.processEvents()
        pane = tab._split_panes["controls"]
        sizes = tab._split_root.sizes()
        assert sizes[1] == 760 + 2 * pane.frameWidth() and sizes[0] >= tab.SPLIT_OTHER_MIN
        # four panes: the row holding Device Control gives it the width too
        tab._activate_split(["shell", "controls", "files", "logcat"])
        tab._even_split_sizes()
        qapp.processEvents()
        top = tab._split_root.widget(0)
        assert top.sizes()[1] == 760 + 2 * pane.frameWidth()
        bottom = tab._split_root.widget(1).sizes()
        assert abs(bottom[0] - bottom[1]) <= 8  # the other row stays even
        # too narrow a window: the panes stay even (the controls fold instead)
        tab._control_view = types.SimpleNamespace(needed_width=lambda: 1200)
        tab._activate_split(["shell", "controls"], Qt.Horizontal)
        tab._even_split_sizes()
        qapp.processEvents()
        even = tab._split_root.sizes()
        assert abs(even[0] - even[1]) <= 8
    finally:
        tab.close_session()
        tab.close()

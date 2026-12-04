"""Where a display tile shows its display.

Only Windows can put scrcpy's window inside a tile. Elsewhere every display
that was started opened a scrcpy window of its own outside TurboADB (Start all:
one after another), while the tiles kept their idle frames. Off Windows a tile
now shows its display with ADB screencap frames, inside the tile. Headless; no
device, adb or scrcpy is used.
"""

import pytest

pytest.importorskip("PyQt5")

DISPLAYS = [
    {"id": 0, "size": "1920x720", "name": "Centre"},
    {"id": 2, "size": "1920x720", "name": "Cluster"},
]


class _Handler:
    serial = "ivi"
    config = None


class _NullDispatcher:
    submitted = 0

    def submit(self, fn, *, on_done=None, on_fail=None, priority=10):
        return True

    def stop(self):
        pass


@pytest.fixture
def screens(monkeypatch):
    """Screencap views start no worker, and no scrcpy may be launched."""
    import turboadb.gui.mirror_panel as mp
    from turboadb.gui import screencap_view

    started = []

    def no_scrcpy(*_args, **_kwargs):
        raise AssertionError("a tile started scrcpy")

    monkeypatch.setattr(screencap_view.ScreencapView, "start", lambda self: started.append(self))
    monkeypatch.setattr(mp, "_MirrorLaunchThread", no_scrcpy)
    return started


def _wall(qapp, displays=DISPLAYS):
    from PyQt5.QtCore import Qt
    from turboadb.gui.display_wall import DisplayWall

    wall = DisplayWall(_Handler(), {"name": "ivi"}, automotive=True, dispatcher=_NullDispatcher())
    wall.setAttribute(Qt.WA_DontShowOnScreen, True)
    wall.resize(1200, 700)
    wall.set_displays([dict(d) for d in displays])
    wall.show()
    qapp.processEvents()
    return wall


def _close(qapp, wall):
    wall.close_panel()
    wall.close()
    wall.deleteLater()
    for _ in range(3):
        qapp.processEvents()


def test_off_windows_a_tile_shows_its_display_inside_the_tile(qapp, monkeypatch, screens):
    import turboadb.gui.mirror_panel as mp
    from turboadb.gui import settings as settings_mod

    monkeypatch.setattr(mp, "_IS_WIN", False)
    wall = _wall(qapp)
    try:
        cluster = wall._tiles[1].panel
        assert all(tile.panel.screen_backend() == "screencap" for tile in wall._tiles)
        assert cluster.btn_mirror.text() == "Start in this tab"
        cluster.start()  # the tile's own Start
        view = cluster.screencap_view()
        assert view is not None and screens == [view]
        assert view.parent() is cluster.container and view.input_display_id == 2
        wall.start_all()  # ...and Start all: every display inside its tile
        assert len(screens) == 2 and wall._tiles[0].panel.screencap_view() is screens[1]

        # a renderer chosen in Settings never turns the tiles into scrcpy windows
        settings_mod.update({"screen_backend": "scrcpy"})
        mp.MirrorPanel.apply_default_backend(wall, "screencap")
        assert cluster.screen_backend() == "screencap"
        assert cluster.screencap_view() is view
    finally:
        settings_mod.update({"screen_backend": "scrcpy"})
        _close(qapp, wall)


def test_off_windows_recording_a_tile_opens_no_scrcpy_window(qapp, monkeypatch, screens):
    import turboadb.gui.mirror_panel as mp

    monkeypatch.setattr(mp, "_IS_WIN", False)
    monkeypatch.setattr(
        mp.QFileDialog, "getSaveFileName", lambda *_a, **_k: ("cluster.mp4", "MP4 video (*.mp4)")
    )
    wall = _wall(qapp)
    try:
        cluster = wall._tiles[1].panel
        recorded = []
        cluster._record_device = lambda path, display_id=None: recorded.append((path, display_id))
        assert "screenrecord" in cluster.btn_record.toolTip()
        cluster.start()
        cluster._toggle_record()
        assert recorded == [("cluster.mp4", 2)]  # recorded on the device
    finally:
        _close(qapp, wall)


def test_on_windows_a_tile_embeds_scrcpy(qapp, monkeypatch):
    import turboadb.gui.mirror_panel as mp

    monkeypatch.setattr(mp, "_IS_WIN", True)
    wall = _wall(qapp)
    try:
        assert all(tile.panel.screen_backend() == "scrcpy" for tile in wall._tiles)
        assert all(tile.panel._backend_override is None for tile in wall._tiles)
    finally:
        _close(qapp, wall)


# ---- 7.1.1: the tiles scroll; a screen window is cut to what shows ------------
FOUR = DISPLAYS + [{"id": 3, "size": "1280x720", "name": "Passenger"},
                   {"id": 4, "size": "800x480", "name": "Rear"}]


def test_the_tiles_do_not_set_the_windows_minimum_height(qapp, screens):
    """A head unit's tiles needed about 720 px of height, and that was the
    minimum of TurboADB's whole window (taller than a 768 px screen leaves).
    In a scroll area they need what the tab's toolbar and a little room do."""
    wall = _wall(qapp, FOUR)
    try:
        assert wall.scroll.widget() is wall.body
        assert wall.minimumSizeHint().height() < 250
        wall.resize(1200, 300)  # shorter than the tiles need: they scroll
        for _ in range(20):
            qapp.processEvents()
        wall._relayout()
        assert wall.body.minimumSizeHint().height() > wall.scroll.viewport().height()
        assert wall.scroll.verticalScrollBar().maximum() > 0
    finally:
        _close(qapp, wall)


def test_a_screen_window_is_cut_to_the_part_of_its_tile_that_shows(qapp, screens):
    """scrcpy's window lies over the tile in a window of its own: scrolled half
    out of sight, the tile's screen window is masked to what shows; scrolled
    away it hides, and back in view it shows whole again."""
    from PyQt5.QtCore import QPoint, QRect
    from PyQt5.QtGui import QRegion
    from PyQt5.QtWidgets import QWidget

    wall = _wall(qapp, FOUR)
    panel = None
    try:
        wall.resize(1200, 300)
        for _ in range(20):
            qapp.processEvents()
        wall._relayout()
        for _ in range(10):
            qapp.processEvents()
        panel = wall._tiles[-1].panel  # a tile of the last row
        host = QWidget(wall.window())
        panel._video_host, panel._child_hwnd = host, 1  # as if scrcpy were embedded
        host.show()
        bar = wall.scroll.verticalScrollBar()
        full = QRect(QPoint(0, 0), panel.container.size())
        top = panel.container.mapTo(wall.body, QPoint(0, 0)).y()
        view = wall.scroll.viewport().height()

        # the visible area's lower edge through the middle of the screen
        bar.setValue(max(0, top + full.height() // 2 - view))
        qapp.processEvents()
        panel._place_video_host()
        shown = panel.shown_part()
        assert not shown.isEmpty() and shown != full
        assert shown.height() < full.height() and shown.top() == 0
        assert host.mask() == QRegion(shown) and not host.isHidden()

        # scrolled so the screen is wholly out of sight: it hides
        bar.setValue(min(bar.maximum(), top + full.height() + 40))
        qapp.processEvents()
        panel._place_video_host()
        if panel.shown_part().isEmpty():
            assert host.isHidden()

        # back with the whole screen in view (both ways: the tiles are wider
        # than the view too, so the page also scrolls sideways): no mask
        wall.scroll.ensureWidgetVisible(panel.container, 0, 0)
        qapp.processEvents()
        panel._place_video_host()
        assert panel.shown_part() == full
        assert host.mask().isEmpty() and not host.isHidden()
    finally:
        if panel is not None:
            panel._video_host, panel._child_hwnd = None, 0
        _close(qapp, wall)

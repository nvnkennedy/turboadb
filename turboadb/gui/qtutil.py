"""Small Qt helpers shared by the GUI panels."""

from __future__ import annotations

from PyQt5.QtCore import (
    QEvent, QEasingCurve, QPropertyAnimation, QRect, Qt, QThread, QTimer, pyqtSignal,
)
from PyQt5.QtWidgets import QFrame, QTabWidget

# Threads parked here stay referenced until they finish, so their QThread C++
# object is never destroyed mid-run (which hard-crashes Qt with
# "QThread: Destroyed while thread is still running").
_parked = set()


class AnimatedTabWidget(QTabWidget):
    """A native Qt tab widget with a small, safe animated tab indicator.

    Only the active-tab underline is animated. The page changes in one step:
    nothing is composited or duplicated (effects on nested pages caused Windows
    to paint a device twice and corrupt the second terminal's rendering), and
    the page is not slid in either. Moving it uncovered a strip of what was
    there before, and dragged the embedded scrcpy window along with it.

    The indicator is drawn under the open tab, or along its top with
    ``indicator_edge="top"`` (the device tabs' stripe), in the colour of the
    tone given to that page with :meth:`set_tab_tone` (the accent without one).
    """

    def __init__(self, parent=None, *, transition_ms: int = 145, indicator_edge: str = "bottom"):
        super().__init__(parent)
        self._transition_ms = max(0, int(transition_ms))
        self._indicator_edge = "top" if indicator_edge == "top" else "bottom"
        self._tab_tones = {}  # page widget -> tone of its indicator
        self._tab_indicator = QFrame(self.tabBar())
        self._tab_indicator.setObjectName("animatedTabIndicator")
        self._tab_indicator.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._tab_indicator.hide()
        self._indicator_animation = QPropertyAnimation(
            self._tab_indicator, b"geometry", self
        )
        self._indicator_animation.setDuration(self._transition_ms)
        self._indicator_animation.setEasingCurve(QEasingCurve.OutCubic)
        # Deferred work runs from timers owned by this widget, so nothing can
        # fire after it is deleted: a QTimer.singleShot lambda on a deleted
        # wrapper raised RuntimeError, which PyQt turns into a process abort.
        self._pending_indicator_index = -1
        self._last_strip_layout = None
        self._sync_timer = self._deferred(self._sync_tab_indicator)
        self._indicator_timer = self._deferred(
            lambda: self._start_indicator_animation(self._pending_indicator_index)
        )
        self.currentChanged.connect(self._animate_tab_indicator)
        self.tabBar().installEventFilter(self)

    def _deferred(self, slot):
        """A zero-delay single-shot timer parented to (and deleted with) this widget."""
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(0)
        timer.timeout.connect(slot)
        return timer

    def _strip_layout(self) -> tuple:
        """What the tab strip's own layout depends on (not the pages')."""
        corners = (self.cornerWidget(Qt.TopLeftCorner), self.cornerWidget(Qt.TopRightCorner))
        return (
            self.size(),
            self.tabBar().sizeHint(),
            self.tabBar().isHidden(),
            tuple(None if w is None else (w.sizeHint(), w.isHidden()) for w in corners),
        )

    def event(self, event):
        """Skip a layout pass that would change nothing.

        Every page shown asks its parent to lay itself out again; QTabWidget
        answers by repainting everything inside it and asking its own parent
        to do the same.  With a tab widget inside a tab widget, each click
        repainted the whole window four to six times, a piece at a time."""
        if event.type() == QEvent.LayoutRequest:
            layout = self._strip_layout()
            if layout == self._last_strip_layout:
                return True
            self._last_strip_layout = layout
        return super().event(event)

    def eventFilter(self, watched, event):
        if watched is self.tabBar() and event.type() in (
            QEvent.Resize,
            QEvent.Show,
            QEvent.LayoutRequest,
        ):
            self._sync_timer.start()
        return super().eventFilter(watched, event)

    def _indicator_rect(self, index=None):
        if index is None:
            index = self.currentIndex()
        if index < 0 or index >= self.count():
            return None
        rect = self.tabBar().tabRect(index)
        if not rect.isValid() or rect.width() < 1:
            return None
        if self._indicator_edge == "top":
            return QRect(rect.left() + 1, rect.top(), max(1, rect.width() - 2), 2)
        height = 3
        return QRect(rect.left(), max(rect.top(), rect.bottom() - height + 1), rect.width(), height)

    def set_tab_tone(self, widget, tone) -> None:
        """Colour the indicator of *widget*'s tab with *tone* (a theme tone such
        as ``"teal"``; None for the accent)."""
        if tone:
            self._tab_tones[widget] = str(tone)
        else:
            self._tab_tones.pop(widget, None)
        if widget is self.currentWidget():
            self._apply_indicator_tone(self.currentIndex())

    def tab_tone(self, widget):
        return self._tab_tones.get(widget)

    def tabRemoved(self, index):  # noqa: N802 (Qt's name)
        """Forget the tones of pages that left (a closed tab's page is deleted)."""
        kept = {}
        for widget, tone in self._tab_tones.items():
            try:
                if self.indexOf(widget) >= 0:
                    kept[widget] = tone
            except RuntimeError:  # its C++ object is gone already
                pass
        self._tab_tones = kept
        super().tabRemoved(index)

    def _apply_indicator_tone(self, index) -> None:
        widget = self.widget(index) if 0 <= index < self.count() else None
        tone = self._tab_tones.get(widget) or ""
        if (self._tab_indicator.property("tone") or "") != tone:
            self._tab_indicator.setProperty("tone", tone or None)
            style = self._tab_indicator.style()
            style.unpolish(self._tab_indicator)
            style.polish(self._tab_indicator)

    def _sync_tab_indicator(self):
        """Place the underline immediately after a resize/layout change."""
        rect = self._indicator_rect()
        if rect is None:
            self._tab_indicator.hide()
            return
        self._indicator_animation.stop()
        self._tab_indicator.setGeometry(rect)
        self._tab_indicator.show()

    def _animate_tab_indicator(self, index):
        """Slide the active underline; never animate or reparent the page."""
        self._apply_indicator_tone(index)
        self._pending_indicator_index = index
        self._indicator_timer.start()

    def _start_indicator_animation(self, index):
        rect = self._indicator_rect(index)
        if rect is None:
            self._tab_indicator.hide()
            return
        if not self._tab_indicator.isVisible() or self._transition_ms == 0:
            self._sync_tab_indicator()
            return
        start = self._tab_indicator.geometry()
        if start == rect:
            return
        self._indicator_animation.stop()
        self._indicator_animation.setStartValue(start)
        self._indicator_animation.setEndValue(rect)
        self._tab_indicator.show()
        self._indicator_animation.start()


def icon_only(button) -> None:
    """Show *button* as its icon alone.  Its label becomes its accessible name
    and leads its tooltip, so the keyboard, screen readers and a hover still
    name it."""
    text = button.text().replace("&", "")
    if not text:
        return
    button.setAccessibleName(text)
    tip = button.toolTip()
    button.setToolTip(text if not tip else (tip if tip.startswith(text) else f"{text}: {tip}"))
    button.setText("")
    button.setProperty("iconOnly", True)  # a narrower padding (theme.py)


def _unpark(t) -> None:
    _parked.discard(t)


def park_thread(t) -> None:
    """Keep *t* (a QThread) alive until Qt has deleted it, even after the widget
    that owns it is closed — e.g. a device tab closed while its connect thread
    is still waiting on a slow remote adb server. Safe to call just before
    start(); a thread that will never start must not be parked, since it never
    finishes and would stay referenced for good (a closing panel parks only a
    dispatcher that is running: see ``thread_running``).

    The reference is held until ``destroyed``, not ``finished``: a QThread that
    Python still owns when it asks for ``deleteLater`` can be garbage-collected
    (which deletes the C++ object) while that delete is still queued, and Qt
    then carries the queued delete out on freed memory — a native crash with no
    Python traceback, in whatever ran next.
    """
    if t is None or t in _parked:
        return
    try:
        finished = t.isFinished()
    except RuntimeError:  # the C++ object is already gone
        return
    if finished:
        return
    _parked.add(t)
    t.finished.connect(t.deleteLater)
    t.destroyed.connect(lambda *_args: _unpark(t))


def thread_running(t) -> bool:
    """``t.isRunning()`` that treats a missing or already-deleted QThread as stopped.

    Threads connected to ``finished -> deleteLater`` leave a Python wrapper whose
    C++ object is gone; calling ``isRunning()`` on it raises ``RuntimeError``.
    """
    if t is None:
        return False
    try:
        return t.isRunning()
    except RuntimeError:
        return False


class FunctionThread(QThread):
    """Run ``fn()`` off the UI thread and report its result or error by signal."""

    done = pyqtSignal(object)
    fail = pyqtSignal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            result = self.fn()
        except Exception as exc:
            self.fail.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.done.emit(result)


# ---- panel job helpers (append-only section) -------------------------------


def run_job(jobs, fn, on_done=None, on_fail=None):
    """Run ``fn()`` on a :class:`FunctionThread` tracked in the *jobs* list.

    ``on_done(result)`` / ``on_fail(message)`` are delivered on the UI thread.
    The job removes itself from *jobs* and schedules its own deletion when it
    finishes, so owners never keep stale wrappers.  Pair with
    :func:`close_jobs` when the owning widget closes.
    """
    job = FunctionThread(fn)
    if on_done is not None:
        job.done.connect(on_done)
    if on_fail is not None:
        job.fail.connect(on_fail)

    def _forget(j=job):
        try:
            jobs.remove(j)
        except ValueError:
            pass

    job.finished.connect(_forget)
    # Parking before start() keeps the wrapper referenced even if the owner
    # drops *jobs*; park_thread also schedules deleteLater on finish.
    jobs.append(job)
    park_thread(job)
    job.start()
    return job


def unwrap(res):
    """Turn a safe-mode/raw handler result into a plain value or raise.

    Shared by every panel that calls the engine from a worker thread, so one
    result convention is decoded in one place.
    """
    from ..results import CommandResult, OperationResult

    if isinstance(res, OperationResult):
        if not res.success:
            raise res.error or RuntimeError(f"{res.action or 'ADB operation'} failed")
        res = res.value
    if isinstance(res, CommandResult):
        if not res.ok:
            raise RuntimeError(res.stderr or "ADB command failed")
        res = res.text
    if res is False:
        raise RuntimeError("device rejected the command")
    return res


_ICON_CACHE = {}


def cached_icon(name, tone=None):
    """One shared ``QIcon`` per ``(name, tone)``.

    Icons read their colour from the palette at paint time, so a single
    instance still follows live theme switches — a fresh icon per table row or
    list item only wasted memory.
    """
    key = (name, tone)
    cached = _ICON_CACHE.get(key)
    if cached is None:
        from .icons import icon

        cached = _ICON_CACHE[key] = icon(name, tone)
    return cached


def page_toolbar(hspacing: int = 8, vspacing: int = 6, margins=(12, 8, 12, 8)):
    """``(widget, layout)`` for a page's top toolbar row.

    The layout is a :class:`flowlayout.ToolbarFlowLayout`, so a narrow tab wraps
    the row instead of widening the whole window (see ARCHITECTURE.md).
    """
    from PyQt5.QtWidgets import QWidget

    from .flowlayout import ToolbarFlowLayout

    toolbar = QWidget()
    toolbar.setObjectName("pageToolbar")
    toolbar.setAttribute(Qt.WA_StyledBackground, True)
    row = ToolbarFlowLayout(toolbar, hspacing=hspacing, vspacing=vspacing)
    row.setContentsMargins(*margins)
    return toolbar, row


def disconnect_signals(obj, names=("done", "fail")) -> None:
    """Disconnect every slot from the named signals of *obj* (missing/deleted ok)."""
    if obj is None:
        return
    for name in names:
        try:
            getattr(obj, name).disconnect()
        except (AttributeError, TypeError, RuntimeError):
            pass


def close_jobs(jobs, names=("done", "fail")) -> None:
    """Detach and park every job in *jobs* without blocking the UI thread.

    Result signals are disconnected first, so a job finishing after its owner
    closed can never call back into a deleted widget.  Running threads stay
    referenced (``park_thread``) until they finish; nothing waits here.
    """
    for job in list(jobs):
        disconnect_signals(job, names)
        park_thread(job)
    del jobs[:]


# ---- two-line list rows (the sidebar's devices and saved targets) ----------
# The second, smaller and dimmer line of a list row (a device's serial and
# state, a saved target's address): item.setData(SECOND_LINE, "...").
SECOND_LINE = 0x0100 + 1  # Qt.UserRole + 1
# How far a row is drawn in from the list's left edge, in pixels (the session
# tree's levels): item.setData(INDENT, 14).
INDENT = 0x0100 + 2
# A row that opens and closes (a folder of saved targets): True while open,
# False while closed; the delegate draws its ▾ / ▸ in the indent.
BRANCH_OPEN = 0x0100 + 3


def make_two_line_delegate(parent):
    """A delegate that draws a row's text, and under it its :data:`SECOND_LINE`
    in a smaller, dimmer font, each cut with "..." on its own when the list is
    narrow (a serial never disappears off the right edge with the name).  A
    row without a second line is drawn as before."""
    from PyQt5.QtCore import QRect
    from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPalette
    from PyQt5.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

    class TwoLineDelegate(QStyledItemDelegate):
        @staticmethod
        def _small(font):
            small = QFont(font)
            size = font.pointSizeF()
            if size > 0:
                small.setPointSizeF(max(6.0, size * 0.86))
            else:
                small.setPixelSize(max(8, int(font.pixelSize() * 0.86)))
            return small

        def sizeHint(self, option, index):
            size = super().sizeHint(option, index)
            if index.data(SECOND_LINE):
                size.setHeight(size.height() + QFontMetrics(self._small(option.font)).height() + 2)
            return size

        @staticmethod
        def _indented(option, index):
            """*option* moved in by the row's INDENT, and its ▾ / ▸ drawn there."""
            indent = int(index.data(INDENT) or 0)
            if not indent:
                return option
            moved = QStyleOptionViewItem(option)
            moved.rect = option.rect.adjusted(indent, 0, 0, 0)
            return moved

        @staticmethod
        def _twisty(painter, option, index):
            state = index.data(BRANCH_OPEN)
            if state is None:
                return
            from . import icons

            side = 12
            indent = int(index.data(INDENT) or 0)
            left = option.rect.left() + max(0, indent - side - 1)
            top = option.rect.top() + (option.rect.height() - side) // 2
            icons.icon("chevron-down" if state else "chevron-right", "dim").paint(
                painter, QRect(left, top, side, side))

        def paint(self, painter, option, index):
            self._twisty(painter, option, index)
            option = self._indented(option, index)
            second = index.data(SECOND_LINE)
            if not second:
                super().paint(painter, option, index)
                return
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            widget = opt.widget
            style = widget.style() if widget is not None else QApplication.style()
            first = opt.text
            opt.text = ""  # the background, selection and icon only
            style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)
            rect = style.subElementRect(QStyle.SE_ItemViewItemText, opt, widget)
            selected = bool(opt.state & QStyle.State_Selected)
            colour = opt.palette.color(QPalette.HighlightedText if selected else QPalette.Text)
            dim = QColor(colour)
            if not selected:
                dim.setAlphaF(0.62)
            small = self._small(opt.font)
            big_metrics, small_metrics = QFontMetrics(opt.font), QFontMetrics(small)
            top = rect.top() + max(0, (rect.height() - big_metrics.height()
                                       - small_metrics.height() - 2) // 2)
            painter.save()
            painter.setFont(opt.font)
            painter.setPen(colour)
            painter.drawText(QRect(rect.left(), top, rect.width(), big_metrics.height()),
                             int(Qt.AlignLeft | Qt.AlignVCenter),
                             big_metrics.elidedText(first, Qt.ElideRight, rect.width()))
            painter.setFont(small)
            painter.setPen(dim)
            painter.drawText(
                QRect(rect.left(), top + big_metrics.height() + 2, rect.width(),
                      small_metrics.height()),
                int(Qt.AlignLeft | Qt.AlignVCenter),
                small_metrics.elidedText(str(second), Qt.ElideRight, rect.width()))
            painter.restore()

    return TwoLineDelegate(parent)

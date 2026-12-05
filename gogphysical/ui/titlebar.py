"""Barre de titre intégrée (fenêtre sans bordure Windows).

- glisser la barre déplace la fenêtre (startSystemMove : l'ancrage Windows
  « Aero Snap » reste disponible) ;
- double-clic : agrandir / restaurer ;
- les bords de la fenêtre restent redimensionnables (startSystemResize).
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QWidget

from gogphysical.assets import asset
from gogphysical.i18n import tr

from gogphysical.ui import theme
from gogphysical.ui.widgets import label

RESIZE_MARGIN = 6


class CaptionButton(QPushButton):
    """Bouton dessiné (réduire, agrandir/restaurer, fermer)."""

    def __init__(self, kind: str, parent=None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.maximized = False
        self.setFixedSize(QSize(46, 36))
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.ArrowCursor)
        self.setObjectName("Caption")
        tips = {"min": tr("window.minimize"), "max": tr("window.maximize"), "close": tr("window.close")}
        self.setToolTip(tips[kind])

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        hover = self.underMouse()
        down = self.isDown()
        if hover or down:
            if self.kind == "close":
                bg = QColor("#c42b1c" if down else "#e81123")
            else:
                bg = QColor(theme.SURFACE_2 if not down else theme.BORDER)
            p.fillRect(self.rect(), bg)
        color = QColor("white") if (hover and self.kind == "close") else QColor(theme.TEXT if hover else theme.MUTED)
        pen = QPen(color)
        pen.setWidthF(1.0)
        p.setPen(pen)
        c = QPointF(self.width() / 2, self.height() / 2)
        s = 5.0
        if self.kind == "min":
            p.drawLine(QPointF(c.x() - s, c.y()), QPointF(c.x() + s, c.y()))
        elif self.kind == "max":
            if self.maximized:
                p.drawRect(QRectF(c.x() - s, c.y() - s + 2, 2 * s - 2, 2 * s - 2))
                p.drawLine(QPointF(c.x() - s + 2, c.y() - s), QPointF(c.x() + s, c.y() - s))
                p.drawLine(QPointF(c.x() + s, c.y() - s), QPointF(c.x() + s, c.y() + s - 2))
            else:
                p.drawRect(QRectF(c.x() - s, c.y() - s, 2 * s, 2 * s))
        else:
            p.setRenderHint(QPainter.Antialiasing, True)
            p.drawLine(QPointF(c.x() - s, c.y() - s), QPointF(c.x() + s, c.y() + s))
            p.drawLine(QPointF(c.x() + s, c.y() - s), QPointF(c.x() - s, c.y() + s))
        p.end()

    def enterEvent(self, e) -> None:
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self.update()
        super().leaveEvent(e)


class TitleBar(QWidget):
    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.win = window
        self.setObjectName("TitleBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(36)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 0, 0)
        lay.setSpacing(6)
        icon = QLabel()
        icon.setPixmap(QIcon(asset("icon.png")).pixmap(QSize(20, 20)))
        lay.addWidget(icon)
        lay.addSpacing(6)
        logo = label("GOG", "TitleLogoAccent")
        lay.addWidget(logo)
        lay.addSpacing(5)
        lay.addWidget(label("Physical", "TitleLogo"))
        lay.addStretch(1)
        self.btn_min = CaptionButton("min")
        self.btn_max = CaptionButton("max")
        self.btn_close = CaptionButton("close")
        lay.setSpacing(0)
        for b in (self.btn_min, self.btn_max, self.btn_close):
            lay.addWidget(b)
        self.btn_min.clicked.connect(window.showMinimized)
        self.btn_max.clicked.connect(self.toggle_maximize)
        self.btn_close.clicked.connect(window.close)

    def toggle_maximize(self) -> None:
        if self.win.isMaximized():
            self.win.showNormal()
        else:
            self.win.showMaximized()

    def sync_state(self) -> None:
        m = self.win.isMaximized()
        self.btn_max.maximized = m
        self.btn_max.setToolTip(tr("window.restore") if m else tr("window.maximize"))
        self.btn_max.update()

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            handle = self.win.windowHandle()
            if handle is not None:
                handle.startSystemMove()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self.toggle_maximize()
            e.accept()


class EdgeResizer(QObject):
    """Redimensionnement par les bords d'une fenêtre sans cadre."""

    CURSORS = {
        Qt.LeftEdge: Qt.SizeHorCursor, Qt.RightEdge: Qt.SizeHorCursor,
        Qt.TopEdge: Qt.SizeVerCursor, Qt.BottomEdge: Qt.SizeVerCursor,
        Qt.LeftEdge | Qt.TopEdge: Qt.SizeFDiagCursor, Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor,
        Qt.RightEdge | Qt.TopEdge: Qt.SizeBDiagCursor, Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor,
    }

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self.win = window
        self._cursor_set = False
        QApplication.instance().installEventFilter(self)

    def _edges(self, global_pos: QPoint):
        if self.win.isMaximized() or self.win.isFullScreen():
            return Qt.Edges()
        g = self.win.frameGeometry()
        x, y = global_pos.x(), global_pos.y()
        edges = Qt.Edges()
        if g.top() <= y <= g.bottom():
            if g.left() <= x < g.left() + RESIZE_MARGIN:
                edges |= Qt.LeftEdge
            elif g.right() - RESIZE_MARGIN < x <= g.right():
                edges |= Qt.RightEdge
        if g.left() <= x <= g.right():
            if g.top() <= y < g.top() + RESIZE_MARGIN:
                edges |= Qt.TopEdge
            elif g.bottom() - RESIZE_MARGIN < y <= g.bottom():
                edges |= Qt.BottomEdge
        return edges

    def _set_cursor(self, edges) -> None:
        shape = self.CURSORS.get(edges)
        if shape is not None:
            if self._cursor_set:
                QGuiApplication.changeOverrideCursor(QCursor(shape))
            else:
                QGuiApplication.setOverrideCursor(QCursor(shape))
                self._cursor_set = True
        elif self._cursor_set:
            QGuiApplication.restoreOverrideCursor()
            self._cursor_set = False

    def eventFilter(self, obj, event) -> bool:
        t = event.type()
        if t not in (QEvent.MouseMove, QEvent.MouseButtonPress, QEvent.HoverMove):
            return False
        if not isinstance(obj, QWidget) or obj.window() is not self.win:
            return False
        try:
            gpos = event.globalPosition().toPoint()
        except AttributeError:
            return False
        if t == QEvent.MouseButtonPress:
            edges = self._edges(gpos)
            if edges and event.button() == Qt.LeftButton:
                handle = self.win.windowHandle()
                if handle is not None and handle.startSystemResize(edges):
                    return True
            return False
        if not (QApplication.mouseButtons() & Qt.LeftButton):
            self._set_cursor(self._edges(gpos))
        return False

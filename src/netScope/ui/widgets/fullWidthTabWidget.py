"""Tab widget whose tabs share the full width equally, labels centered.

These are the app's top-level switch, so their labels are larger than the rest
of the interface and the open one carries the thicker accent bar. How a tab is
marked, and why the colours come from the palette, is in tabStyling.
"""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QFont, QResizeEvent
from PySide6.QtWidgets import QApplication, QTabBar, QTabWidget, QWidget

from netScope.ui.widgets.tabStyling import styleKey, tabStyleSheet

labelScale = 1.15  # of the interface's own text size
accentBar = 3  # px of accent along the top of the open tab
padding = "5px 10px"
# The scope of this widget's own style, so the tabs on a page keep theirs.
scope = 'QTabWidget[topLevelTabs="true"]'


class FullWidthTabBar(QTabBar):
    def tabSizeHint(self, index: int) -> QSize:
        size = super().tabSizeHint(index)
        tabWidget = self.parentWidget()
        if self.count() and tabWidget is not None:
            size.setWidth(tabWidget.width() // self.count())
        return size


class FullWidthTabWidget(QTabWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTabBar(FullWidthTabBar(self))
        # Scoped on a property, not the object name: the window renames this.
        self.setProperty("topLevelTabs", True)
        font = QFont()
        font.setPointSizeF(font.pointSizeF() * labelScale)
        font.setWeight(QFont.Weight.DemiBold)
        self.tabBar().setFont(font)
        self.styledFor: tuple[str, str, str] | None = None
        self.applyTheme()
        application = QApplication.instance()
        if application is not None:
            # Deprecated in Qt 6 but still the one signal that carries the new
            # palette; a test fails loudly if a future PySide6 drops it.
            application.paletteChanged.connect(self.applyTheme)

    def applyTheme(self, *_args: object) -> None:
        """Set the open tab apart, and join it to the page it belongs to."""
        built = styleKey(self)
        if built == self.styledFor:
            return
        self.styledFor = built
        self.setStyleSheet(tabStyleSheet(self, scope, accentBar, padding))

    def resizeEvent(self, event: QResizeEvent) -> None:
        # Tab widths derive from the widget width, so a resize must make the
        # tab bar re-query its size hints. QTabBar has no public relayout;
        # re-setting the icon size is the standard way to force one.
        super().resizeEvent(event)
        tabBar = self.tabBar()
        tabBar.setIconSize(tabBar.iconSize())

"""Tests for the full-width tab widget."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from netScope.ui.widgets import fullWidthTabWidget, tabStyling
from netScope.ui.widgets.fullWidthTabWidget import FullWidthTabWidget


def tabsFillHalves(tabWidget: FullWidthTabWidget) -> bool:
    tabBar = tabWidget.tabBar()
    share = tabWidget.width() // tabBar.count()
    return all(abs(tabBar.tabRect(i).width() - share) <= 1 for i in range(tabBar.count()))


def rule(style: str, selector: str) -> str:
    """What one rule of a stylesheet declares."""
    return style.split(selector, 1)[1].split("}", 1)[0]


def withTabs(qtbot, *titles: str) -> FullWidthTabWidget:
    tabWidget = FullWidthTabWidget()
    qtbot.addWidget(tabWidget)
    for title in titles or ("First", "Second"):
        tabWidget.addTab(QWidget(), title)
    return tabWidget


def testTabsShareWidthEqually(qtbot) -> None:
    tabWidget = withTabs(qtbot)
    tabWidget.resize(600, 400)
    tabWidget.show()

    qtbot.waitUntil(lambda: tabsFillHalves(tabWidget), timeout=5000)


def testTabsKeepEqualShareAfterResize(qtbot) -> None:
    tabWidget = withTabs(qtbot)
    tabWidget.resize(600, 400)
    tabWidget.show()
    qtbot.waitUntil(lambda: tabsFillHalves(tabWidget), timeout=5000)

    tabWidget.resize(840, 400)

    qtbot.waitUntil(lambda: tabsFillHalves(tabWidget), timeout=5000)


def testTheLabelsStandOutFromTheRestOfTheInterface(qtbot) -> None:
    tabWidget = withTabs(qtbot, "Search Parameters")

    font = tabWidget.tabBar().font()
    assert font.bold()
    assert font.pointSizeF() > QFont().pointSizeF()


def testTheOpenTabIsPaintedLikeThePageBelowIt(qtbot) -> None:
    """Tab and page share one surface; that is what says the page belongs to the tab."""
    tabWidget = withTabs(qtbot, "Search Parameters", "Search Results")
    style = tabWidget.styleSheet()

    openTab = rule(style, "QTabBar::tab:selected {")
    # Left to Qt to resolve while painting, so the tab cannot drift from its page.
    assert "background: palette(window)" in openTab
    assert "border-bottom: 1px solid palette(window)" in openTab  # it opens into the page
    accent = QApplication.instance().palette().color(QPalette.ColorRole.Highlight).name()
    assert f"border-top: {fullWidthTabWidget.accentBar}px solid {accent}" in openTab
    assert "font-weight: bold" in openTab

    closedTab = rule(style, "> QTabBar::tab {")
    assert "background: palette(window)" not in closedTab  # a ground of its own
    assert "font-weight: normal" in closedTab
    assert "background: palette(window)" in rule(style, "::pane {")


def testTheDerivedTonesFollowTheApplicationsPalette(qtbot, qapp) -> None:
    """The closed tabs' ground is worked out here, so it has to follow a theme change.

    A colour no real theme uses, so this cannot pass on the palette the suite
    happens to run under. The palette is in place by the time the application
    says it changed - the colour scheme signal comes too early to read.
    """
    tabWidget = withTabs(qtbot)
    original = qapp.palette()
    try:
        palette = QPalette(original)
        palette.setColor(QPalette.ColorRole.Window, QColor("#123456"))
        palette.setColor(QPalette.ColorRole.WindowText, QColor("#ffffff"))

        qapp.setPalette(palette)  # as the system does when it switches theme
        qtbot.wait(20)

        ground = tabStyling.blend(
            QColor("#123456"), QColor("#ffffff"), tabStyling.closedGround
        ).name()
        assert f"background: {ground}" in rule(tabWidget.styleSheet(), "> QTabBar::tab {")
    finally:
        qapp.setPalette(original)


def testTheSubTabsInsideAPageKeepTheirOwnLook(qtbot) -> None:
    """The style is scoped to this widget, so a tab widget on a page is untouched."""
    tabWidget = withTabs(qtbot)

    assert 'QTabWidget[topLevelTabs="true"]' in tabWidget.styleSheet()
    assert tabWidget.property("topLevelTabs") is True


def testThreeTabsShareThirds(qtbot) -> None:
    tabWidget = withTabs(qtbot, "One", "Two", "Three")
    tabWidget.resize(600, 400)
    tabWidget.show()

    qtbot.waitUntil(lambda: tabsFillHalves(tabWidget), timeout=5000)


def testTheAccentFollowsThePalettesHighlight(qtbot, qapp) -> None:
    """The accent bar marks the open tab in the theme's own highlight colour."""
    tabWidget = withTabs(qtbot)
    original = qapp.palette()
    try:
        palette = QPalette(original)
        palette.setColor(QPalette.ColorRole.Highlight, QColor("#abcdef"))

        qapp.setPalette(palette)
        qtbot.wait(20)

        openTab = rule(tabWidget.styleSheet(), "QTabBar::tab:selected {")
        assert "solid #abcdef" in openTab
    finally:
        qapp.setPalette(original)

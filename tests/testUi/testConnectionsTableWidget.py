"""Tests for the Active Connections table."""

from __future__ import annotations

from netScope.models.connectionEntry import ConnectionEntry
from netScope.ui.activity.connectionsTableWidget import ConnectionsTableWidget, destinationText


def entry(program="app.exe", ip="1.1.1.1", host="", port=443, protocol="TCP", count=1):
    return ConnectionEntry(program, ip, host, port, protocol, count)


def testTheTableStartsEmpty(qtbot) -> None:
    widget = ConnectionsTableWidget()
    qtbot.addWidget(widget)
    assert widget.rowCount() == 0
    assert widget.headerLabel.text() == "Active Connections (0)"
    headers = [widget.table.horizontalHeaderItem(c).text() for c in range(5)]
    assert headers == ["Program", "Destination", "Port", "Protocol", "Count"]


def testEntriesAreShown(qtbot) -> None:
    widget = ConnectionsTableWidget()
    qtbot.addWidget(widget)
    widget.setEntries([entry(host="example.com", count=3), entry(program="b.exe", ip="8.8.8.8")])
    assert widget.rowCount() == 2
    assert widget.headerLabel.text() == "Active Connections (2)"
    row = [widget.table.item(0, c).text() for c in range(5)]
    assert row == ["app.exe", "example.com (1.1.1.1)", "443", "TCP", "3"]
    assert widget.table.item(1, 1).text() == "8.8.8.8"


def testDestinationText() -> None:
    assert destinationText(entry(host="a.com")) == "a.com (1.1.1.1)"
    assert destinationText(entry()) == "1.1.1.1"
    assert destinationText(entry(host="1.1.1.1")) == "1.1.1.1"


def testTheTableIsReadOnlyAndClearWorks(qtbot) -> None:
    widget = ConnectionsTableWidget()
    qtbot.addWidget(widget)
    widget.setEntries([entry()])
    assert widget.table.editTriggers() == widget.table.EditTrigger.NoEditTriggers
    assert widget.table.alternatingRowColors()
    widget.clear()
    assert widget.rowCount() == 0


def testThePortColumnFitsAFiveDigitPort(qtbot) -> None:
    widget = ConnectionsTableWidget()
    qtbot.addWidget(widget)
    widget.resize(900, 400)
    widget.show()
    widget.setEntries([entry(port=8009), entry(port=65535), entry(protocol="UDP", count=12345)])
    qtbot.waitExposed(widget)
    metrics = widget.table.fontMetrics()
    assert widget.table.columnWidth(2) >= metrics.horizontalAdvance("65535") + 20
    assert widget.table.columnWidth(3) >= metrics.horizontalAdvance("Protocol") + 12
    assert widget.table.columnWidth(4) >= metrics.horizontalAdvance("12345") + 20
    assert widget.table.horizontalHeader().sectionResizeMode(1) == (
        widget.table.horizontalHeader().ResizeMode.Stretch
    )


def testDetailedSpeedsModeShowsFormatsAndSortsBySpeed(qtbot) -> None:
    widget = ConnectionsTableWidget()
    qtbot.addWidget(widget)
    widget.resize(1000, 400)
    widget.show()

    assert not widget.detailedSpeedsEnabled
    assert widget.table.isColumnHidden(5)
    assert widget.table.isColumnHidden(6)

    widget.setDetailedSpeedsEnabled(True)
    assert widget.detailedSpeedsEnabled
    assert not widget.table.isColumnHidden(5)
    assert not widget.table.isColumnHidden(6)

    widget.setEntries(
        [
            ConnectionEntry("idle.exe", "9.9.9.9", "", 443, "TCP", 1, 0.0, 0.0),
            ConnectionEntry("busy.exe", "1.1.1.1", "", 443, "TCP", 2, 1250.0, 24.5),
            ConnectionEntry("mid.exe", "8.8.8.8", "", 53, "UDP", 1, 12.4, 3.2),
        ]
    )
    qtbot.waitExposed(widget)
    assert [widget.table.item(r, 0).text() for r in range(3)] == ["busy.exe", "mid.exe", "idle.exe"]
    assert widget.table.item(0, 5).text() == "1,250 Kbps"
    assert widget.table.item(0, 6).text() == "24.5 Kbps"
    assert widget.table.item(2, 5).text() == "0.0 Kbps"
    assert "Detailed Speeds" in widget.headerLabel.text()

    metrics = widget.table.fontMetrics()
    assert widget.table.columnWidth(5) >= metrics.horizontalAdvance("99,999 Kbps") + 20
    assert widget.table.columnWidth(6) >= metrics.horizontalAdvance("99,999 Kbps") + 20

    widget.setDetailedSpeedsEnabled(False)
    assert widget.table.isColumnHidden(5)
    assert widget.table.isColumnHidden(6)
    assert widget.headerLabel.text() == "Active Connections (3)"

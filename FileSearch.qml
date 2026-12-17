import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: root
  property var shell: null
  property var manifest: null
  property bool opened: false
  property bool contents: false
  property bool showHidden: false
  property bool busy: false
  property bool scanning: false
  property bool more: false
  property bool workerReady: false
  property bool launching: false
  property int generation: 0
  property int selectedIndex: 0
  property string status: ""
  readonly property string helper: Qt.resolvedUrl("search.py").toString().replace(/^file:\/\//, "")
  readonly property color foreground: Commons.Color.menu.text
  readonly property color background: Commons.Color.menu.background
  readonly property string fontFamily: Style.font.menuFamily

  function open(payloadJson) {
    opened = true
    showHidden = false
    if (workerReady) send({op: "refresh"})
    else searchProc.running = true
    contents = false
    searchField.text = ""
    results.clear()
    status = ""
    busy = false
    scanning = false
    more = false
    selectedIndex = 0
    Qt.callLater(function() { searchField.forceActiveFocus() })
  }
  function close() {
    opened = false
    launching = false
    launchDelay.stop()
    generation++
    debounce.stop()
    if (workerReady) send({op: "cancel"})
  }
  function dismiss() {
    if (shell) shell.hide("beni.file-search")
    else close()
  }
  function scheduleSearch() {
    generation++
    debounce.stop()
    if (workerReady) send({op: "cancel"})
    scanning = false
    results.clear()
    selectedIndex = 0
    pointerGate.reset()
    status = ""
    more = false
    busy = opened && searchField.text.trim().length > 0
    if (busy) {
      debounce.restart()
    }
  }
  function send(message) {
    searchProc.write(JSON.stringify(message) + "\n")
  }
  function runSearch() {
    if (!opened || !searchField.text.trim()) return
    if (workerReady)
      send({op: "query", id: generation, text: searchField.text, contents: contents,
            hidden: showHidden})
    else searchProc.running = true
  }
  function moveSelection(delta) {
    if (!results.count) return
    pointerGate.reset()
    selectedIndex = (selectedIndex + delta + results.count) % results.count
    resultList.positionViewAtIndex(selectedIndex, ListView.Contain)
  }
  function activate(action) {
    if (!results.count || actionProc.running || launching) return
    actionProc.action = action
    actionProc.command = ["/usr/bin/python", "-B", helper, action, results.get(selectedIndex).path]
    status = action === "copy" ? "Copying path…" : "Opening…"
    if (action === "copy") actionProc.running = true
    else {
      // Release the exclusive layer-shell keyboard grab before opening an
      // application. Keep this component alive to report failures and only
      // tell the host to dismiss after the launch has completed.
      launching = true
      launchDelay.restart()
    }
  }
  function actionFailed(message) {
    status = message
    launching = false
    Qt.callLater(function() { searchField.forceActiveFocus() })
  }

  ListModel { id: results }
  PointerMoveGate { id: pointerGate; referenceItem: card }
  Timer { id: debounce; interval: 150; onTriggered: { stop(); root.runSearch() } }
  Timer { id: clearNotice; interval: 1800; onTriggered: root.status = "" }
  Timer { id: launchDelay; interval: 100; onTriggered: actionProc.running = true }

  Process {
    id: searchProc
    command: ["/usr/bin/python", "-B", Qt.resolvedUrl("finder.py").toString().replace(/^file:\/\//, "")]
    stdinEnabled: true
    onStarted: {
      root.workerReady = true
      if (root.opened) {
        root.send({op: "refresh", hidden: root.showHidden})
        if (!debounce.running) root.runSearch()
      }
    }
    stdout: SplitParser {
      onRead: function(data) {
        if (!root.opened) return
        var reply = JSON.parse(data)
        if (reply.id !== root.generation) return
        var selected = results.count ? results.get(root.selectedIndex).path : ""
        if (!reply.append) {
          results.clear()
          root.selectedIndex = 0
        }
        for (var i = 0; i < reply.results.length; i++) {
          results.append(reply.results[i])
          if (reply.results[i].path === selected) root.selectedIndex = results.count - 1
        }
        root.busy = false
        root.more = reply.more === true
        root.scanning = reply.scanning === true
        if (reply.error) root.status = reply.error
      }
    }
    onExited: {
      root.workerReady = false
      root.busy = false
      root.scanning = false
      if (root.opened) root.status = "Search stopped. Type to try again."
    }
  }

  Process {
    id: actionProc
    property string action: ""
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        if (!root.opened) return
        try {
          var reply = JSON.parse(text)
          if (reply.error) root.actionFailed(reply.error)
          else if (actionProc.action === "copy") {
            root.status = "Path copied"
            clearNotice.restart()
          } else root.dismiss()
        } catch (e) { root.actionFailed("Could not complete the action. Please try again.") }
      }
    }
    onExited: function(code) {
      if (code !== 0 && root.opened) root.actionFailed("Could not complete the action. Please try again.")
    }
  }

  PanelWindow {
    id: panel
    visible: root.opened && !root.launching
    anchors { top: true; bottom: true; left: true; right: true }
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.namespace: "beni-file-search"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive

    Rectangle { anchors.fill: parent; color: Commons.Color.menu.scrim }
    MouseArea { anchors.fill: parent; onClicked: root.dismiss() }

    BorderSurface {
      id: card
      anchors.centerIn: parent
      width: Math.min(Style.space(760), panel.width - Style.gapsOut * 2)
      height: Math.min(Style.space(590), panel.height - Style.gapsOut * 2)
      radius: Style.cornerRadius
      color: root.background
      borderSpec: Border.surfaceSpec("menu", "border", Commons.Color.menu.border, Math.max(1, Style.space(2)))
      padding: Style.spacing.panelPadding
      MouseArea { anchors.fill: parent; onClicked: searchField.forceActiveFocus() }

      Column {
        anchors.fill: parent
        anchors.leftMargin: card.contentLeftInset
        anchors.rightMargin: card.contentRightInset
        anchors.topMargin: card.contentTopInset
        anchors.bottomMargin: card.contentBottomInset
        spacing: Style.spacing.md

        Item {
          width: parent.width
          height: Style.space(42)
          TextInput {
            id: searchField
            anchors.left: parent.left
            anchors.right: modeLabel.left
            anchors.rightMargin: Style.spacing.md
            anchors.verticalCenter: parent.verticalCenter
            font.family: root.fontFamily
            font.pixelSize: Style.font.heading
            color: root.foreground
            selectionColor: Commons.Color.menu.selectedBackground
            selectedTextColor: Commons.Color.menu.selectedText
            clip: true
            focus: true
            selectByMouse: true
            onTextChanged: root.scheduleSearch()
            Keys.priority: Keys.BeforeItem
            Keys.onPressed: function(event) {
              if (event.key === Qt.Key_Escape) root.dismiss()
              else if (event.key === Qt.Key_C && (event.modifiers & Qt.ControlModifier)) root.activate("copy")
              else if (event.key === Qt.Key_H && (event.modifiers & Qt.ControlModifier)) {
                if (!event.isAutoRepeat) {
                  root.showHidden = !root.showHidden
                  root.scheduleSearch()
                  if (root.workerReady) root.send({op: "refresh", hidden: root.showHidden})
                }
              } else if (event.key === Qt.Key_T && (event.modifiers & Qt.ControlModifier)) {
                root.contents = !root.contents
                root.scheduleSearch()
              } else if ((event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab)
                         && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))) {
                const backwards = event.key === Qt.Key_Backtab || (event.modifiers & Qt.ShiftModifier)
                root.moveSelection(backwards ? -1 : 1)
              } else if (event.key === Qt.Key_Up) root.moveSelection(-1)
              else if (event.key === Qt.Key_Down) root.moveSelection(1)
              else if (event.key === Qt.Key_PageUp) root.moveSelection(-7)
              else if (event.key === Qt.Key_PageDown) root.moveSelection(7)
              else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                root.activate((event.modifiers & Qt.ShiftModifier) ? "reveal" : "open")
              else return
              event.accepted = true
            }
            Text {
              visible: !searchField.text && !searchField.preeditText
              text: "Search files and folders…"
              color: root.foreground
              opacity: 0.55
              font: searchField.font
            }
          }
          Text {
            id: modeLabel
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: (root.contents ? "Names + contents" : "Names")
                  + (root.showHidden ? " · Hidden on" : "")
            color: root.foreground
            opacity: 0.65
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
            MouseArea {
              anchors.fill: parent
              cursorShape: Qt.PointingHandCursor
              onClicked: {
                root.contents = !root.contents
                root.scheduleSearch()
                searchField.forceActiveFocus()
              }
            }
          }
        }

        Item {
          width: parent.width
          height: parent.height - Style.space(42) - footer.height - parent.spacing * 2
          ListView {
            id: resultList
            anchors.fill: parent
            model: results
            clip: true
            spacing: Style.space(4)
            boundsBehavior: Flickable.StopAtBounds
            delegate: Rectangle {
              id: row
              required property int index
              required property string name
              required property string path
              required property string parentPath
              required property bool isFolder
              required property bool contentMatch
              readonly property bool selected: index === root.selectedIndex
              readonly property color ink: selected ? Commons.Color.menu.selectedText : root.foreground
              width: ListView.view.width
              height: Math.max(Style.space(60), Style.font.title + Style.font.caption + Style.space(20))
              radius: Style.cornerRadius
              color: selected ? Commons.Color.menu.selectedBackground : "transparent"
              Text {
                id: icon
                anchors.left: parent.left
                anchors.leftMargin: Style.space(12)
                anchors.verticalCenter: parent.verticalCenter
                width: Style.space(30)
                text: row.isFolder ? "" : "󰈔"
                color: row.ink
                font.family: root.fontFamily
                font.pixelSize: Style.font.heading
              }
              Column {
                anchors.left: icon.right
                anchors.right: parent.right
                anchors.rightMargin: Style.space(12)
                anchors.verticalCenter: parent.verticalCenter
                spacing: Style.space(3)
                Text {
                  width: parent.width
                  text: row.name + (row.contentMatch ? "  ·  Content match" : "")
                  textFormat: Text.PlainText
                  elide: Text.ElideRight
                  color: row.ink
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.title
                }
                Text {
                  width: parent.width
                  text: row.parentPath
                  textFormat: Text.PlainText
                  elide: Text.ElideMiddle
                  color: row.ink
                  opacity: 0.65
                  font.family: root.fontFamily
                  font.pixelSize: Style.font.caption
                }
              }
              MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onPositionChanged: function(mouse) {
                  if (pointerGate.moved(row, mouse)) root.selectedIndex = row.index
                }
                onClicked: function(mouse) {
                  root.selectedIndex = row.index
                  root.activate((mouse.modifiers & Qt.ShiftModifier) ? "reveal" : "open")
                }
              }
            }
          }
          Text {
            anchors.centerIn: parent
            width: parent.width - Style.space(40)
            visible: !results.count
            text: root.busy || root.scanning ? "Searching…" : root.status ? root.status : searchField.text.trim()
                  ? "No matches" : "Type a file or folder name."
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            color: root.foreground
            opacity: 0.65
            font.family: root.fontFamily
            font.pixelSize: Style.font.title
          }
        }

        Column {
          id: footer
          width: parent.width
          spacing: Style.space(6)
          Text {
            width: parent.width
            text: root.status || (root.busy ? "Searching names…" : root.scanning
                  ? "Searching…" : root.more
                  ? "Showing the first " + results.count + " results · Refine your search"
                  : results.count ? results.count + " results" : "")
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: root.foreground
            opacity: 0.65
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
          }
          Text {
            width: parent.width
            text: "Enter Open   Shift+Enter Reveal   Ctrl+C Copy path   Ctrl+T Contents   Ctrl+H Hidden"
            wrapMode: Text.Wrap
            color: root.foreground
            opacity: 0.55
            font.family: root.fontFamily
            font.pixelSize: Style.font.caption
          }
        }
      }
    }
  }
}

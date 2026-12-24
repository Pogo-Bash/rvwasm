// Not an application: what Qt's QML import scanner (native/run/overnight.sh, step plasmashell-qml-scan) reads besides Debian's Plasma QML, so
// that these QML modules, which are built but which no QML of Debian's Plasma imports, are linked into plasmashell too. Third-party widgets
// (store widgets, Global Themes' widgets) import them: LocalStorage and Settings for saved state, XmlListModel for feeds, Particles
// for drawing, Positioning for places, Qt.labs.animation. A module that is not linked is "module is not installed" and the widget shows an error box.
import QtQuick
import QtQuick.LocalStorage
import QtQuick.Particles
import QtQml.XmlListModel
import Qt.labs.settings
import Qt.labs.animation
import QtPositioning

Item {}

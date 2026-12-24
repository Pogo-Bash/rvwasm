# The two QML modules of powerdevil 6.3.6's panel applets that other widgets import (Global Themes' control hubs, the system tray's applets): the battery
# monitor's (org.kde.plasma.private.batterymonitor: power profiles, inhibitions) and the brightness applet's (org.kde.plasma.private.brightnesscontrolplugin: screen
# brightness, night light, keyboard backlight), from powerdevil's source (POWERDEVIL_SRC), in a project of their own. They are D-Bus clients (net.hadess.PowerProfiles,
# org.kde.ScreenBrightness, KWin's night light ...): this machine has none of those services, and they report "nothing there" (no battery, no backlight), which is
# true. The applets' QML packages are not installed (the tray would list "Battery and Brightness" with nothing in it); only what other widgets import.
cmake_minimum_required(VERSION 3.16)
project(powerdevil-parts VERSION 6.3.6)
set(QT_MIN_VERSION "6.7.0")
set(KF6_MIN_VERSION "6.10.0")
find_package(ECM ${KF6_MIN_VERSION} REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
set(KDE_COMPILERSETTINGS_LEVEL "5.82")
include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)
include(ECMQtDeclareLoggingCategory)
include(ECMQmlModule)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
find_package(Qt6 ${QT_MIN_VERSION} CONFIG REQUIRED COMPONENTS Core DBus Gui Qml Quick)
find_package(KF6 ${KF6_MIN_VERSION} REQUIRED COMPONENTS I18n Service)
find_package(QCoro6 REQUIRED COMPONENTS Core DBus)
qcoro_enable_coroutines()
remove_definitions(-DQT_NO_CAST_FROM_ASCII -DQT_NO_CAST_FROM_BYTEARRAY)
add_definitions(-DTRANSLATION_DOMAIN=\"plasma_applet_org.kde.plasma.battery\")
add_subdirectory(${POWERDEVIL_SRC}/applets/batterymonitor/plugin batterymonitor)
add_subdirectory(${POWERDEVIL_SRC}/applets/brightness/plugin brightness)

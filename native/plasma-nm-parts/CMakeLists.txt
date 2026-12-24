# The parts of plasma-nm 6.3.6 that the panel's Networks applet needs, for one static program (plasmashell): the applet's QML package
# (org.kde.plasma.networkmanagement) and its C++ half, plasmanm_internal (models, handler, connection icon; QML module
# org.kde.plasma.networkmanagement), from plasma-nm's source (PLASMA_NM_SRC), in a project of their own: plasma-nm's top level wants
# the KCM, kded module, VPN plugins and the connection editor (Qt Widgets dialogs, Qca, OpenConnect) that a panel applet does not.
#   - plasmanm_editor is not built: its UiUtils and Configuration (the two files the models use) are compiled into plasmanm_internal, and
#     the editor dialog that Handler opens for enterprise Wi-Fi (nativeqt-plasma-nm.diff, applied by the fetch step) is left out: the one
#     network this machine has, the page's relay (nq-networkmanager), is open.
#   - there is no ModemManager on the machine: KF6 ModemManagerQt finds no modems.
# Needs (build-kf.sh / build-clib.sh first): NetworkManagerQt, ModemManagerQt, KWallet, QCoro6 (Core, DBus), and the libnm and ModemManager headers.
cmake_minimum_required(VERSION 3.16)
project(plasma-nm-parts VERSION 6.3.6)
set(QT_MIN_VERSION "6.7.0")
set(KF6_MIN_VERSION "6.10.0")
find_package(ECM ${KF6_MIN_VERSION} REQUIRED NO_MODULE)
set(CMAKE_MODULE_PATH ${ECM_MODULE_PATH})
set(KDE_COMPILERSETTINGS_LEVEL "5.82")  # (plasma-nm's own: its code uses signals/slots/emit)
include(KDEInstallDirs)
include(KDECMakeSettings)
include(KDECompilerSettings NO_POLICY_SCOPE)
include(ECMQtDeclareLoggingCategory)
include(ECMQmlModule)
include(GenerateExportHeader)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
find_package(Qt6 ${QT_MIN_VERSION} CONFIG REQUIRED COMPONENTS Core DBus Gui Network Quick Qml Widgets)
find_package(KF6 ${KF6_MIN_VERSION} REQUIRED COMPONENTS CoreAddons DBusAddons I18n KIO NetworkManagerQt Notifications Service
    Solid Wallet WidgetsAddons WindowSystem Config)
find_package(Plasma ${PROJECT_VERSION} REQUIRED)
add_subdirectory(${NQ_CMAKE_DIR}/modemmanager-stub modemmanager-stub)
find_package(PkgConfig REQUIRED)
pkg_check_modules(NETWORKMANAGER IMPORTED_TARGET libnm)
find_package(QCoro6 REQUIRED COMPONENTS Core DBus)
qcoro_enable_coroutines()
include(${NQ_CMAKE_DIR}/nq-plugins.cmake)
add_definitions(-DQT_NO_URL_CAST_FROM_STRING -DTRANSLATION_DOMAIN=\"plasmanetworkmanagement-libs\")
remove_definitions(-DQT_NO_CAST_FROM_ASCII -DQT_NO_CAST_FROM_BYTEARRAY)
set(L ${PLASMA_NM_SRC}/libs)

add_library(plasmanm_internal STATIC)
# (the export headers of the two libraries this replaces: static, nothing to export)
file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/plasmanm_internal_export.h "#pragma once\n#define PLASMANM_INTERNAL_EXPORT\n#define PLASMANM_INTERNAL_NO_EXPORT\n")
file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/plasmanm_editor_export.h "#pragma once\n#define PLASMANM_EDITOR_EXPORT\n#define PLASMANM_EDITOR_NO_EXPORT\n")
ecm_qt_declare_logging_category(plasmanm_internal HEADER plasma_nm_libs.h IDENTIFIER PLASMA_NM_LIBS_LOG CATEGORY_NAME org.kde.plasma.nm.libs DESCRIPTION "Plasma NM (libs)" EXPORT PLASMANM)
ecm_qt_declare_logging_category(plasmanm_internal HEADER plasma_nm_editor.h IDENTIFIER PLASMA_NM_EDITOR_LOG CATEGORY_NAME org.kde.plasma.nm.editor DESCRIPTION "Plasma NM (editor)" EXPORT PLASMANM)
target_sources(plasmanm_internal PRIVATE
    ${L}/models/appletproxymodel.cpp ${L}/models/creatableconnectionsmodel.cpp ${L}/models/editorproxymodel.cpp ${L}/models/kcmidentitymodel.cpp
    ${L}/models/mobileproxymodel.cpp ${L}/models/networkitemslist.cpp ${L}/models/networkmodel.cpp ${L}/models/networkmodelitem.cpp
    ${L}/configurationproxy.cpp ${L}/handler.cpp ${L}/availabledevices.cpp ${L}/connectionicon.cpp ${L}/enabledconnections.cpp ${L}/enums.cpp
    ${L}/networkstatus.cpp ${L}/wirelessstatus.cpp
    ${L}/editor/configuration.cpp ${L}/editor/uiutils.cpp
)
target_include_directories(plasmanm_internal PUBLIC ${CMAKE_CURRENT_BINARY_DIR} ${L} ${L}/models ${L}/editor)
target_link_libraries(plasmanm_internal PUBLIC KF6::NetworkManagerQt KF6::ModemManagerQt PkgConfig::NETWORKMANAGER QCoro6::Core
    PRIVATE Qt6::Qml Qt6::Widgets KF6::I18n KF6::Notifications KF6::Service KF6::Wallet KF6::WindowSystem KF6::KIOGui KF6::Solid
    KF6::ConfigCore QCoro6::DBus)
ecm_add_qml_module(plasmanm_internal URI org.kde.plasma.networkmanagement GENERATE_PLUGIN_SOURCE)
ecm_finalize_qml_module(plasmanm_internal)

# The applet's QML package
plasma_install_package(${PLASMA_NM_SRC}/applet org.kde.plasma.networkmanagement)

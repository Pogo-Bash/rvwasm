# nq-networkmanager: a stand-in for NetworkManager's D-Bus service (org.freedesktop.NetworkManager on the system bus) that shows ONE Wi-Fi
# network, the page's network relay, to plasma-nm's applet and NetworkManagerQt. Our own code (nqnetworkmanager.cpp, beside this file);
# built by shared/build-kf-shared.sh nqnetworkmanager as a native dylink.0 main module on the shared QtCore/QtDBus (like knshandler).
cmake_minimum_required(VERSION 3.16)
project(NqNetworkManager VERSION 1.0)
find_package(Qt6 6.6.0 CONFIG REQUIRED Core DBus)
set(CMAKE_AUTOMOC ON)
add_executable(nq-networkmanager nqnetworkmanager.cpp)
target_link_libraries(nq-networkmanager Qt6::Core Qt6::DBus)
install(TARGETS nq-networkmanager DESTINATION lib/libexec)

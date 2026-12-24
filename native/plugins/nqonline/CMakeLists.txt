# nqonline: see nqonline.cpp. Included by plasma-workspace-extra.cmake (static, linked into plasmashell).
cmake_minimum_required(VERSION 3.16)
find_package(Qt6 REQUIRED COMPONENTS Network)
qt_add_plugin(nqonline STATIC CLASS_NAME NqOnlineBackendFactory)
target_sources(nqonline PRIVATE nqonline.cpp)
target_link_libraries(nqonline PRIVATE Qt6::Network Qt6::NetworkPrivate)
set_target_properties(nqonline PROPERTIES AUTOMOC ON)

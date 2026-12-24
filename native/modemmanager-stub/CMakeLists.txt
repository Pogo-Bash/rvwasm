# A stand-in for KF6 ModemManagerQt (and the few ModemManager constants it brings): plasma-nm's applet asks it about modems, and this machine has none
# (no ModemManager, no USB, no radio): findModemDevice() finds nothing and modemDevices() is empty, which is what ModemManagerQt itself answers on a
# computer without modems. Only the part of the API plasma-nm 6.3.6 calls (native/plasma-nm-parts). Included by plasma-nm-parts/CMakeLists.txt.
find_package(Qt6 REQUIRED COMPONENTS Core)
add_library(nq_modemmanagerqt STATIC mmstub.cpp include/ModemManagerQt/modemmanagerqt.h)
set_target_properties(nq_modemmanagerqt PROPERTIES AUTOMOC ON)
target_include_directories(nq_modemmanagerqt PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_link_libraries(nq_modemmanagerqt PUBLIC Qt6::Core)
add_library(KF6::ModemManagerQt ALIAS nq_modemmanagerqt)

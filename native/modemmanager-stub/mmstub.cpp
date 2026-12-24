#include "ModemManagerQt/modemmanagerqt.h"

namespace ModemManager
{
ModemDevice::Ptr findModemDevice(const QString &)
{
    return ModemDevice::Ptr();
}
ModemDevice::List modemDevices()
{
    return ModemDevice::List();
}
}

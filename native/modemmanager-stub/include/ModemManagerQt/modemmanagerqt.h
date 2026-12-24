// A stand-in for KF6 ModemManagerQt: no modems (native/modemmanager-stub/CMakeLists.txt). The names and signatures are ModemManagerQt's, for the
// calls plasma-nm 6.3.6 makes.
#pragma once
#include <QFlags>
#include <QList>
#include <QObject>
#include <QPair>
#include <QSharedPointer>
#include <QString>
#include <ModemManager/ModemManager.h>

namespace ModemManager
{
struct SignalQualityPair {
    uint signal = 0;
    bool recent = false;
};

class ModemInterface : public QObject
{
    Q_OBJECT
public:
    typedef QSharedPointer<ModemInterface> Ptr;
    typedef QList<Ptr> List;
    explicit ModemInterface(QObject *parent = nullptr) : QObject(parent) {}
};

class Modem : public ModemInterface
{
    Q_OBJECT
public:
    typedef QSharedPointer<Modem> Ptr;
    typedef QList<Ptr> List;
    typedef QFlags<MMModemAccessTechnology> AccessTechnologies;
    typedef QFlags<MMModemMode> ModemModes;
    explicit Modem(QObject *parent = nullptr) : ModemInterface(parent) {}
    uint unlockRequired() const { return MM_MODEM_LOCK_NONE; }
    SignalQualityPair signalQuality() const { return SignalQualityPair(); }
    QString device() const { return QString(); }
    AccessTechnologies accessTechnologies() const { return AccessTechnologies(); }
    ModemModes currentModes() const { return ModemModes(); }
Q_SIGNALS:
    void signalQualityChanged(const ModemManager::SignalQualityPair &quality);
    void accessTechnologiesChanged(QFlags<MMModemAccessTechnology> technologies);
    void currentModesChanged();
    void unlockRequiredChanged(MMModemLock lock);
};

class Modem3gpp : public ModemInterface
{
    Q_OBJECT
public:
    typedef QSharedPointer<Modem3gpp> Ptr;
    typedef QList<Ptr> List;
    QString operatorName() const { return QString(); }
};

class ModemCdma : public ModemInterface
{
    Q_OBJECT
public:
    typedef QSharedPointer<ModemCdma> Ptr;
    typedef QList<Ptr> List;
    uint nid() const { return 0; }
};

class ModemDevice : public QObject
{
    Q_OBJECT
public:
    typedef QSharedPointer<ModemDevice> Ptr;
    typedef QList<Ptr> List;
    enum InterfaceType { ModemInterface, GsmInterface, CdmaInterface };
    QString uni() const { return QString(); }
    QString device() const { return QString(); }
    QString udi() const { return QString(); }
    bool hasInterface(InterfaceType) const { return false; }
    ModemManager::ModemInterface::Ptr interface(InterfaceType) const { return ModemManager::ModemInterface::Ptr(); }
};

ModemDevice::Ptr findModemDevice(const QString &uni);
ModemDevice::List modemDevices();
}
Q_DECLARE_OPERATORS_FOR_FLAGS(QFlags<MMModemAccessTechnology>)
Q_DECLARE_OPERATORS_FOR_FLAGS(QFlags<MMModemMode>)

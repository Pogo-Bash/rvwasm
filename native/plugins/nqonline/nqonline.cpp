// A QNetworkInformation backend that says "Online": this machine has no NetworkManager (the only Linux backend built here needs its D-Bus
// service) and no GIO, so QNetworkInformation::instance() is null, and KDE code that asks it (Plasma's weather data engine, Comic Strip,
// KIO's network checks) reads a null pointer or waits forever for "Online". The page's relay is the network, and when it is down the
// requests fail with their own errors. Built as a Qt plugin (static into plasmashell: native/plasma-workspace-extra.cmake; shared
// side module for the nqs disk if a dynamic program wants it).
#include <private/qnetworkinformation_p.h>

class NqOnlineBackend : public QNetworkInformationBackend
{
    Q_OBJECT
public:
    NqOnlineBackend()
    {
        setReachability(QNetworkInformation::Reachability::Online);
    }
    QString name() const override
    {
        return QStringLiteral("nqonline");
    }
    QNetworkInformation::Features featuresSupported() const override
    {
        return QNetworkInformation::Feature::Reachability;
    }
};

class NqOnlineBackendFactory : public QNetworkInformationBackendFactory
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QNetworkInformationBackendFactory_iid FILE "nqonline.json")
public:
    QString name() const override
    {
        return QStringLiteral("nqonline");
    }
    QNetworkInformation::Features featuresSupported() const override
    {
        return QNetworkInformation::Feature::Reachability;
    }
    QNetworkInformationBackend *create(QNetworkInformation::Features requested) const override
    {
        if (!(requested & QNetworkInformation::Feature::Reachability)) {
            return nullptr;
        }
        return new NqOnlineBackend;
    }
};

#include "nqonline.moc"

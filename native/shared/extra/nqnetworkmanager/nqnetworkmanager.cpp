// nq-networkmanager: a stand-in for NetworkManager's D-Bus service that shows ONE Wi-Fi network, "rvRelay" (the page's network relay,
// the machine's only link), to plasma-nm's applet and KF6 NetworkManagerQt. There is no NetworkManager here and no Wi-Fi hardware: the
// machine has one Ethernet-like interface whose frames the page carries over a WebSocket (tools/net-relay.py). What this program tells
// the desktop is what is true of that:
//   - the page injects a small status frame into the machine's receive ring every few seconds and on every change (Ethertype 0x88B5,
//     source 02:52:56:00:00:01, payload "RVNET1" + one byte: 1 relay connected, 0 lost or none, 2 reconnecting; the page's timer is slowed
//     in a hidden tab, so silence only counts after 3 minutes);
//   - frames say "connected": rvRelay is an access point in range, the device is activated on it, with the interface's real address,
//     gateway and DNS; frames say anything else, or none arrive (a page with no relay, or one that has stopped): the device is disconnected and the
//     list of networks is empty (the network is out of range). It comes back by itself.
//   - connecting, disconnecting, adding connections, switching Wi-Fi off: the relay is not the desktop's to switch, those calls
//     fail with org.freedesktop.NetworkManager.PermissionDenied. There is no Bluetooth and nothing here pretends otherwise.
// The objects and their properties follow NM's D-Bus API (the introspection files of KF6 NetworkManagerQt, which plasma-nm reads through).
// Environment: NQ_NM_BUS=session (a test bus instead of the system bus), NQ_NM_IFACE (the interface whose address and counters are
// shown; default: the first non-loopback IPv4 interface), NQ_NM_VERBOSE=1.
#include <QtCore>
#include <QtDBus>

#include <arpa/inet.h>
#include <fcntl.h>
#include <ifaddrs.h>
#include <linux/if_packet.h>
#include <net/if.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

namespace
{
using Paths = QList<QDBusObjectPath>;
using UIntList = QList<uint>;
using UIntListList = QList<UIntList>;
using VarMapList = QList<QVariantMap>;
using VarMapMap = QMap<QString, QVariantMap>;
using StringMap = QMap<QString, QString>;

struct StateReason {
    uint state = 0;
    uint reason = 0;
};
}
Q_DECLARE_METATYPE(StateReason)

static QDBusArgument &operator<<(QDBusArgument &a, const StateReason &s)
{
    a.beginStructure();
    a << s.state << s.reason;
    a.endStructure();
    return a;
}
static const QDBusArgument &operator>>(const QDBusArgument &a, StateReason &s)
{
    a.beginStructure();
    a >> s.state >> s.reason;
    a.endStructure();
    return a;
}

namespace
{
const QString NM = QStringLiteral("org.freedesktop.NetworkManager");
const QString PATH_MANAGER = QStringLiteral("/org/freedesktop/NetworkManager");
const QString PATH_SETTINGS = QStringLiteral("/org/freedesktop/NetworkManager/Settings");
const QString PATH_SETTINGS_CONN = QStringLiteral("/org/freedesktop/NetworkManager/Settings/1");
const QString PATH_DEVICE = QStringLiteral("/org/freedesktop/NetworkManager/Devices/1");
const QString PATH_AP = QStringLiteral("/org/freedesktop/NetworkManager/AccessPoint/1");
const QString PATH_ACTIVE = QStringLiteral("/org/freedesktop/NetworkManager/ActiveConnection/1");
const QString PATH_IP4 = QStringLiteral("/org/freedesktop/NetworkManager/IP4Config/1");
const QString PATH_DHCP4 = QStringLiteral("/org/freedesktop/NetworkManager/DHCP4Config/1");
const QString PATH_AGENT = QStringLiteral("/org/freedesktop/NetworkManager/AgentManager");
const QString PATH_OBJMGR = QStringLiteral("/org/freedesktop");
const QString PATH_NONE = QStringLiteral("/");
const QString SSID = QStringLiteral("rvRelay");
const QString UUID = QStringLiteral("7a1c0e52-3f1b-4d4e-9b6a-0e7276526c61");
const QString IF_PROPS = QStringLiteral("org.freedesktop.DBus.Properties");
const QString IF_INTRO = QStringLiteral("org.freedesktop.DBus.Introspectable");
const QString IF_OBJMGR = QStringLiteral("org.freedesktop.DBus.ObjectManager");
const QString IF_MANAGER = NM;
const QString IF_DEVICE = NM + QStringLiteral(".Device");
const QString IF_WIRELESS = NM + QStringLiteral(".Device.Wireless");
const QString IF_STATS = NM + QStringLiteral(".Device.Statistics");
const QString IF_AP = NM + QStringLiteral(".AccessPoint");
const QString IF_SETTINGS = NM + QStringLiteral(".Settings");
const QString IF_SETCONN = NM + QStringLiteral(".Settings.Connection");
const QString IF_ACTIVE = NM + QStringLiteral(".Connection.Active");
const QString IF_IP4 = NM + QStringLiteral(".IP4Config");
const QString IF_DHCP4 = NM + QStringLiteral(".DHCP4Config");
const QString IF_AGENT = NM + QStringLiteral(".AgentManager");
const QString DENIED = NM + QStringLiteral(".PermissionDenied");
const QString DENIED_TEXT = QStringLiteral("rvRelay is this machine's only link, carried by the page: it cannot be switched or edited from here");

bool verbose = false;
void vlog(const QString &s)
{
    if (verbose)
        fprintf(stderr, "nq-networkmanager: %s\n", qPrintable(s));
}

QDBusObjectPath P(const QString &p)
{
    return QDBusObjectPath(p);
}

uint uptimeSeconds()
{
    QFile f(QStringLiteral("/proc/uptime"));
    if (f.open(QIODevice::ReadOnly))
        return QString::fromLatin1(f.readAll()).section(QLatin1Char(' '), 0, 0).section(QLatin1Char('.'), 0, 0).toUInt();
    return 0;
}

// What the machine's interface really is: address, prefix, gateway, DNS, hardware address, counters.
struct NetInfo {
    QString name;
    QString mac = QStringLiteral("02:00:00:00:00:01");
    quint32 addr = 0; // network byte order (NM's 'au' addresses)
    quint32 gateway = 0;
    uint prefix = 0;
    UIntList dns;
    quint64 rx = 0, tx = 0;
    uint mtu = 1500;
    bool hasAddress() const { return addr != 0; }
};

QString readSys(const QString &name, const QString &file)
{
    QFile f(QStringLiteral("/sys/class/net/%1/%2").arg(name, file));
    if (f.open(QIODevice::ReadOnly))
        return QString::fromLatin1(f.readAll()).trimmed();
    return QString();
}

NetInfo readNetInfo()
{
    NetInfo n;
    const QString want = qEnvironmentVariable("NQ_NM_IFACE");
    struct ifaddrs *list = nullptr;
    if (getifaddrs(&list) == 0) {
        for (struct ifaddrs *i = list; i; i = i->ifa_next) {
            if (!i->ifa_addr || i->ifa_addr->sa_family != AF_INET || (i->ifa_flags & IFF_LOOPBACK) || !(i->ifa_flags & IFF_UP))
                continue;
            if (!want.isEmpty() && want != QLatin1String(i->ifa_name))
                continue;
            n.name = QString::fromLatin1(i->ifa_name);
            n.addr = reinterpret_cast<struct sockaddr_in *>(i->ifa_addr)->sin_addr.s_addr;
            if (i->ifa_netmask)
                n.prefix = qPopulationCount(uint(reinterpret_cast<struct sockaddr_in *>(i->ifa_netmask)->sin_addr.s_addr));
            break;
        }
        freeifaddrs(list);
    }
    if (n.name.isEmpty() && !want.isEmpty())
        n.name = want;
    if (!n.name.isEmpty()) {
        const QString mac = readSys(n.name, QStringLiteral("address"));
        if (!mac.isEmpty())
            n.mac = mac.toUpper();
        n.rx = readSys(n.name, QStringLiteral("statistics/rx_bytes")).toULongLong();
        n.tx = readSys(n.name, QStringLiteral("statistics/tx_bytes")).toULongLong();
        const uint mtu = readSys(n.name, QStringLiteral("mtu")).toUInt();
        if (mtu)
            n.mtu = mtu;
    }
    QFile route(QStringLiteral("/proc/net/route"));
    if (route.open(QIODevice::ReadOnly)) {
        const auto lines = QString::fromLatin1(route.readAll()).split(QLatin1Char('\n'));
        for (int i = 1; i < lines.size(); i++) {
            const auto c = lines[i].split(QRegularExpression(QStringLiteral("\\s+")), Qt::SkipEmptyParts);
            if (c.size() > 2 && c[1] == QLatin1String("00000000")) {
                n.gateway = c[2].toUInt(nullptr, 16); // /proc/net/route prints the address as the CPU reads it: host order = network order bytes on LE
                break;
            }
        }
    }
    QFile resolv(QStringLiteral("/etc/resolv.conf"));
    if (resolv.open(QIODevice::ReadOnly)) {
        const auto lines = QString::fromLatin1(resolv.readAll()).split(QLatin1Char('\n'));
        for (const QString &l : lines) {
            if (l.startsWith(QLatin1String("nameserver "))) {
                struct in_addr a;
                if (inet_pton(AF_INET, l.mid(11).trimmed().toLatin1().constData(), &a) == 1)
                    n.dns << a.s_addr;
            }
        }
    }
    return n;
}

QString dotted(quint32 netOrder)
{
    struct in_addr a;
    a.s_addr = netOrder;
    char buf[INET_ADDRSTRLEN] = {};
    inet_ntop(AF_INET, &a, buf, sizeof buf);
    return QString::fromLatin1(buf);
}

struct Iface {
    QMap<QString, QVariant> props;
    QSet<QString> writable;
};
struct Node {
    QMap<QString, Iface> ifaces;
};

struct Method {
    QString inSig, outSig;
};

// The signature of the methods and signals each interface serves (for Introspect and nothing else: calls are dispatched by name).
const QMap<QString, QMap<QString, Method>> &methodTable()
{
    static const QMap<QString, QMap<QString, Method>> t = {
        {IF_MANAGER,
         {{QStringLiteral("GetDevices"), {QString(), QStringLiteral("ao")}},
          {QStringLiteral("GetAllDevices"), {QString(), QStringLiteral("ao")}},
          {QStringLiteral("GetDeviceByIpIface"), {QStringLiteral("s"), QStringLiteral("o")}},
          {QStringLiteral("ActivateConnection"), {QStringLiteral("ooo"), QStringLiteral("o")}},
          {QStringLiteral("AddAndActivateConnection"), {QStringLiteral("a{sa{sv}}oo"), QStringLiteral("oo")}},
          {QStringLiteral("DeactivateConnection"), {QStringLiteral("o"), QString()}},
          {QStringLiteral("Enable"), {QStringLiteral("b"), QString()}},
          {QStringLiteral("Sleep"), {QStringLiteral("b"), QString()}},
          {QStringLiteral("Reload"), {QStringLiteral("u"), QString()}},
          {QStringLiteral("GetPermissions"), {QString(), QStringLiteral("a{ss}")}},
          {QStringLiteral("CheckConnectivity"), {QString(), QStringLiteral("u")}},
          {QStringLiteral("state"), {QString(), QStringLiteral("u")}}}},
        {IF_DEVICE, {{QStringLiteral("Disconnect"), {QString(), QString()}}, {QStringLiteral("Delete"), {QString(), QString()}}}},
        {IF_WIRELESS,
         {{QStringLiteral("GetAccessPoints"), {QString(), QStringLiteral("ao")}},
          {QStringLiteral("GetAllAccessPoints"), {QString(), QStringLiteral("ao")}},
          {QStringLiteral("RequestScan"), {QStringLiteral("a{sv}"), QString()}}}},
        {IF_SETTINGS,
         {{QStringLiteral("ListConnections"), {QString(), QStringLiteral("ao")}},
          {QStringLiteral("GetConnectionByUuid"), {QStringLiteral("s"), QStringLiteral("o")}},
          {QStringLiteral("AddConnection"), {QStringLiteral("a{sa{sv}}"), QStringLiteral("o")}},
          {QStringLiteral("AddConnectionUnsaved"), {QStringLiteral("a{sa{sv}}"), QStringLiteral("o")}},
          {QStringLiteral("ReloadConnections"), {QString(), QStringLiteral("b")}}}},
        {IF_SETCONN,
         {{QStringLiteral("GetSettings"), {QString(), QStringLiteral("a{sa{sv}}")}},
          {QStringLiteral("GetSecrets"), {QStringLiteral("s"), QStringLiteral("a{sa{sv}}")}},
          {QStringLiteral("Update"), {QStringLiteral("a{sa{sv}}"), QString()}},
          {QStringLiteral("UpdateUnsaved"), {QStringLiteral("a{sa{sv}}"), QString()}},
          {QStringLiteral("Save"), {QString(), QString()}},
          {QStringLiteral("ClearSecrets"), {QString(), QString()}},
          {QStringLiteral("Delete"), {QString(), QString()}}}},
        {IF_AGENT,
         {{QStringLiteral("Register"), {QStringLiteral("s"), QString()}},
          {QStringLiteral("RegisterWithCapabilities"), {QStringLiteral("su"), QString()}},
          {QStringLiteral("Unregister"), {QString(), QString()}}}},
    };
    return t;
}

class Service : public QDBusVirtualObject
{
public:
    Service(const QDBusConnection &c)
        : bus(c)
    {
        qDBusRegisterMetaType<StateReason>();
        qDBusRegisterMetaType<Paths>();
        qDBusRegisterMetaType<UIntList>();
        qDBusRegisterMetaType<UIntListList>();
        qDBusRegisterMetaType<VarMapList>();
        qDBusRegisterMetaType<VarMapMap>();
        qDBusRegisterMetaType<StringMap>();
        started = uptimeSeconds();
        buildStatic();
        apply(false, true);
        for (const QString &p : nodeCandidates)
            bus.registerVirtualObject(p, this, QDBusConnection::SingleNode);
        bus.registerVirtualObject(PATH_OBJMGR, this, QDBusConnection::SingleNode);
        // the interface's counters, and "no frames for a while" = no relay
        tick.setInterval(1000);
        QObject::connect(&tick, &QTimer::timeout, [this] { onTick(); });
        tick.start();
    }

    // A status frame of the page: state 1 up, anything else down.
    void frame(int state)
    {
        lastFrame.restart();
        haveFrame = true;
        if ((state == 1) != relayUp) {
            relayUp = state == 1;
            vlog(QStringLiteral("frame: relay %1").arg(relayUp ? "up" : "down"));
            apply(relayUp && haveFrame, false);
        }
    }

    QString introspect(const QString &path) const override
    {
        QString x = QStringLiteral("<!DOCTYPE node PUBLIC \"-//freedesktop//DTD D-BUS Object Introspection 1.0//EN\" "
                                   "\"http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd\">\n<node>\n");
        x += QStringLiteral("  <interface name=\"org.freedesktop.DBus.Introspectable\"><method name=\"Introspect\"><arg type=\"s\" direction=\"out\"/></method></interface>\n"
                            "  <interface name=\"org.freedesktop.DBus.Properties\">\n"
                            "    <method name=\"Get\"><arg type=\"s\" direction=\"in\"/><arg type=\"s\" direction=\"in\"/><arg type=\"v\" direction=\"out\"/></method>\n"
                            "    <method name=\"GetAll\"><arg type=\"s\" direction=\"in\"/><arg type=\"a{sv}\" direction=\"out\"/></method>\n"
                            "    <method name=\"Set\"><arg type=\"s\" direction=\"in\"/><arg type=\"s\" direction=\"in\"/><arg type=\"v\" direction=\"in\"/></method>\n"
                            "    <signal name=\"PropertiesChanged\"><arg type=\"s\"/><arg type=\"a{sv}\"/><arg type=\"as\"/></signal>\n"
                            "  </interface>\n");
        if (path == PATH_OBJMGR) {
            x += QStringLiteral("  <interface name=\"org.freedesktop.DBus.ObjectManager\"><method name=\"GetManagedObjects\"><arg type=\"a{oa{sa{sv}}}\" direction=\"out\"/></method>"
                                "<signal name=\"InterfacesAdded\"><arg type=\"o\"/><arg type=\"a{sa{sv}}\"/></signal><signal name=\"InterfacesRemoved\"><arg type=\"o\"/><arg type=\"as\"/></signal></interface>\n");
        }
        const auto it = nodes.constFind(path);
        if (it != nodes.constEnd()) {
            for (auto i = it->ifaces.constBegin(); i != it->ifaces.constEnd(); ++i) {
                x += QStringLiteral("  <interface name=\"%1\">\n").arg(i.key());
                for (auto p = i->props.constBegin(); p != i->props.constEnd(); ++p)
                    x += QStringLiteral("    <property name=\"%1\" type=\"%2\" access=\"%3\"/>\n")
                             .arg(p.key(), QDBusMetaType::typeToSignature(p->metaType()), i->writable.contains(p.key()) ? "readwrite" : "read");
                const auto m = methodTable().value(i.key());
                for (auto mm = m.constBegin(); mm != m.constEnd(); ++mm) {
                    x += QStringLiteral("    <method name=\"%1\">").arg(mm.key());
                    for (const QString &s : splitSig(mm->inSig))
                        x += QStringLiteral("<arg type=\"%1\" direction=\"in\"/>").arg(s);
                    for (const QString &s : splitSig(mm->outSig))
                        x += QStringLiteral("<arg type=\"%1\" direction=\"out\"/>").arg(s);
                    x += QStringLiteral("</method>\n");
                }
                x += QStringLiteral("  </interface>\n");
            }
        }
        // children, so that tools that walk the tree (busctl tree, d-feet) find the objects
        QSet<QString> kids;
        const QString prefix = path.endsWith(QLatin1Char('/')) ? path : path + QLatin1Char('/');
        for (const QString &n : nodes.keys())
            if (n.startsWith(prefix) && n.size() > prefix.size())
                kids.insert(n.mid(prefix.size()).section(QLatin1Char('/'), 0, 0));
        for (const QString &k : kids)
            x += QStringLiteral("  <node name=\"%1\"/>\n").arg(k);
        x += QStringLiteral("</node>\n");
        return x;
    }

    bool handleMessage(const QDBusMessage &m, const QDBusConnection &c) override
    {
        if (m.type() != QDBusMessage::MethodCallMessage)
            return false;
        const QString path = m.path(), iface = m.interface(), member = m.member();
        const QVariantList in = m.arguments();
        if (iface == IF_INTRO && member == QLatin1String("Introspect")) {
            if (path != PATH_OBJMGR && !nodes.contains(path))
                return false;
            return c.send(m.createReply(introspect(path)));
        }
        if (path == PATH_OBJMGR) {
            if (iface == IF_OBJMGR && member == QLatin1String("GetManagedObjects")) {
                // a{oa{sa{sv}}}: built by hand (QDBusObjectPath keys need an ordering Qt does not give)
                QDBusMessage r = m.createReply();
                QDBusArgument arg;
                arg.beginMap(QMetaType::fromType<QDBusObjectPath>(), QMetaType::fromType<VarMapMap>());
                for (auto n = nodes.constBegin(); n != nodes.constEnd(); ++n) {
                    VarMapMap im;
                    for (auto i = n->ifaces.constBegin(); i != n->ifaces.constEnd(); ++i)
                        im.insert(i.key(), propMap(*i));
                    arg.beginMapEntry();
                    arg << P(n.key()) << im;
                    arg.endMapEntry();
                }
                arg.endMap();
                r << QVariant::fromValue(arg);
                return c.send(r);
            }
            return false;
        }
        auto nit = nodes.find(path);
        if (nit == nodes.end())
            return false;
        if (iface == IF_PROPS) {
            if (member == QLatin1String("Get") && in.size() == 2) {
                const auto i = nit->ifaces.constFind(in[0].toString());
                if (i == nit->ifaces.constEnd() || !i->props.contains(in[1].toString()))
                    return c.send(m.createErrorReply(QDBusError::InvalidArgs, QStringLiteral("no such property")));
                return c.send(m.createReply(QVariant::fromValue(QDBusVariant(i->props.value(in[1].toString())))));
            }
            if (member == QLatin1String("GetAll") && in.size() == 1) {
                const auto i = nit->ifaces.constFind(in[0].toString());
                if (i == nit->ifaces.constEnd())
                    return c.send(m.createErrorReply(QDBusError::InvalidArgs, QStringLiteral("no such interface")));
                return c.send(m.createReply(QVariant(propMap(*i))));
            }
            if (member == QLatin1String("Set") && in.size() == 3) {
                const QString ifn = in[0].toString(), name = in[1].toString();
                auto i = nit->ifaces.find(ifn);
                if (i != nit->ifaces.end() && i->writable.contains(name) && ifn == IF_STATS && name == QLatin1String("RefreshRateMs")) {
                    setProp(path, ifn, name, QVariant::fromValue(qdbus_cast<uint>(in[2].value<QDBusVariant>().variant())));
                    flush();
                    return c.send(m.createReply());
                }
                return c.send(m.createErrorReply(DENIED, DENIED_TEXT));
            }
            return false;
        }
        // methods
        auto reply = [&](const QVariantList &out) { QDBusMessage r = m.createReply(); r.setArguments(out); return c.send(r); };
        auto denied = [&] { return c.send(m.createErrorReply(DENIED, DENIED_TEXT)); };
        if (iface == IF_MANAGER) {
            if (member == QLatin1String("GetDevices") || member == QLatin1String("GetAllDevices"))
                return reply({QVariant::fromValue(Paths{P(PATH_DEVICE)})});
            if (member == QLatin1String("GetDeviceByIpIface"))
                return in.value(0).toString() == QLatin1String("wlan0") ? reply({QVariant::fromValue(P(PATH_DEVICE))})
                                                                       : c.send(m.createErrorReply(NM + QStringLiteral(".UnknownDevice"), QStringLiteral("no such device")));
            if (member == QLatin1String("GetPermissions")) {
                StringMap p;
                for (const char *k : {"enable-disable-network", "enable-disable-wifi", "enable-disable-wwan", "enable-disable-wimax", "sleep-wake", "network-control",
                                      "wifi.share.protected", "wifi.share.open", "settings.modify.system", "settings.modify.own", "settings.modify.hostname", "reload", "checkpoint-rollback",
                                      "enable-disable-statistics", "enable-disable-connectivity-check"})
                    p.insert(NM + QLatin1Char('.') + QLatin1String(k), QStringLiteral("no"));
                return reply({QVariant::fromValue(p)});
            }
            if (member == QLatin1String("CheckConnectivity") || member == QLatin1String("state"))
                return reply({nit->ifaces[IF_MANAGER].props.value(member == QLatin1String("state") ? QStringLiteral("State") : QStringLiteral("Connectivity"))});
            if (member == QLatin1String("ActivateConnection")) {
                if (up && in.value(0).value<QDBusObjectPath>().path() == PATH_SETTINGS_CONN)
                    return reply({QVariant::fromValue(P(PATH_ACTIVE))});
                return denied();
            }
            return denied(); // AddAndActivateConnection, DeactivateConnection, Enable, Sleep, Reload ...
        }
        if (iface == IF_DEVICE)
            return denied();
        if (iface == IF_WIRELESS) {
            if (member == QLatin1String("GetAccessPoints") || member == QLatin1String("GetAllAccessPoints"))
                return reply({nit->ifaces[IF_WIRELESS].props.value(QStringLiteral("AccessPoints"))});
            if (member == QLatin1String("RequestScan")) // nothing to scan: the one network is there or it is not
                return reply({});
            return false;
        }
        if (iface == IF_SETTINGS) {
            if (member == QLatin1String("ListConnections"))
                return reply({QVariant::fromValue(Paths{P(PATH_SETTINGS_CONN)})});
            if (member == QLatin1String("GetConnectionByUuid"))
                return in.value(0).toString() == UUID ? reply({QVariant::fromValue(P(PATH_SETTINGS_CONN))})
                                                      : c.send(m.createErrorReply(NM + QStringLiteral(".Settings.InvalidConnection"), QStringLiteral("no such connection")));
            if (member == QLatin1String("ReloadConnections"))
                return reply({true});
            return denied();
        }
        if (iface == IF_SETCONN) {
            if (member == QLatin1String("GetSettings"))
                return reply({QVariant::fromValue(connectionSettings())});
            if (member == QLatin1String("GetSecrets") || member == QLatin1String("ClearSecrets"))
                return member == QLatin1String("GetSecrets") ? reply({QVariant::fromValue(VarMapMap())}) : reply({});
            return denied();
        }
        if (iface == IF_AGENT) // plasma-nm registers its secret agent: nothing here asks for a secret (the network is open)
            return reply({});
        return false;
    }

private:
    static QStringList splitSig(const QString &s)
    {
        QStringList out;
        for (int i = 0; i < s.size();) {
            int j = i;
            int depth = 0;
            do {
                const QChar ch = s[j++];
                if (ch == QLatin1Char('a') && j < s.size() && depth == 0 && s[j] != QLatin1Char('{') && s[j] != QLatin1Char('(')) {
                    continue; // array of a simple type: take the next char too
                }
                if (ch == QLatin1Char('{') || ch == QLatin1Char('('))
                    depth++;
                if (ch == QLatin1Char('}') || ch == QLatin1Char(')'))
                    depth--;
                if (ch == QLatin1Char('a') && depth == 0 && j < s.size())
                    continue;
            } while (depth > 0 && j < s.size());
            out << s.mid(i, j - i);
            i = j;
        }
        return out;
    }

    static QVariantMap propMap(const Iface &i)
    {
        QVariantMap m;
        for (auto p = i.props.constBegin(); p != i.props.constEnd(); ++p)
            m.insert(p.key(), p.value());
        return m;
    }

    VarMapMap connectionSettings() const
    {
        VarMapMap m;
        m[QStringLiteral("connection")] = {{QStringLiteral("id"), SSID},
                                           {QStringLiteral("uuid"), UUID},
                                           {QStringLiteral("type"), QStringLiteral("802-11-wireless")},
                                           {QStringLiteral("interface-name"), QStringLiteral("wlan0")},
                                           {QStringLiteral("autoconnect"), true}};
        m[QStringLiteral("802-11-wireless")] = {{QStringLiteral("ssid"), SSID.toUtf8()}, {QStringLiteral("mode"), QStringLiteral("infrastructure")}};
        m[QStringLiteral("ipv4")] = {{QStringLiteral("method"), QStringLiteral("auto")}};
        m[QStringLiteral("ipv6")] = {{QStringLiteral("method"), QStringLiteral("ignore")}};
        return m;
    }

    void put(const QString &path, const QString &iface, const QString &name, const QVariant &v, bool writable = false)
    {
        nodes[path].ifaces[iface].props[name] = v;
        if (writable)
            nodes[path].ifaces[iface].writable.insert(name);
    }

    // Sets a property and remembers it for the PropertiesChanged signal of flush().
    void setProp(const QString &path, const QString &iface, const QString &name, const QVariant &v)
    {
        auto n = nodes.find(path);
        if (n == nodes.end())
            return;
        auto &props = n->ifaces[iface].props;
        const auto old = props.constFind(name);
        if (old != props.constEnd() && *old == v)
            return;
        props[name] = v;
        changed[{path, iface}].insert(name, v);
    }

    void flush()
    {
        for (auto c = changed.constBegin(); c != changed.constEnd(); ++c) {
            if (!nodes.contains(c.key().first))
                continue;
            for (const QString &sigIface : {IF_PROPS, c.key().second}) {
                QDBusMessage s = QDBusMessage::createSignal(c.key().first, sigIface, QStringLiteral("PropertiesChanged"));
                if (sigIface == IF_PROPS)
                    s << c.key().second << QVariantMap(c.value()) << QStringList();
                else if (c.key().second == IF_MANAGER || c.key().second == IF_WIRELESS || c.key().second == IF_AP || c.key().second == IF_ACTIVE
                         || c.key().second == IF_IP4 || c.key().second == IF_DHCP4 || c.key().second == IF_STATS || c.key().second == IF_SETTINGS
                         || c.key().second == IF_SETCONN)
                    s << QVariantMap(c.value()); // the interface's own signal (NM before 1.0 and some clients): a{sv}
                else
                    continue;
                bus.send(s);
            }
        }
        changed.clear();
    }

    void signal(const QString &path, const QString &iface, const QString &name, const QVariantList &args)
    {
        QDBusMessage s = QDBusMessage::createSignal(path, iface, name);
        s.setArguments(args);
        bus.send(s);
    }

    void buildStatic()
    {
        nodeCandidates = {PATH_MANAGER, PATH_SETTINGS, PATH_SETTINGS_CONN, PATH_DEVICE, PATH_AP, PATH_ACTIVE, PATH_IP4, PATH_DHCP4, PATH_AGENT};
        info = readNetInfo();
        // Manager
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("Devices"), QVariant::fromValue(Paths{P(PATH_DEVICE)}));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("AllDevices"), QVariant::fromValue(Paths{P(PATH_DEVICE)}));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("NetworkingEnabled"), true);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("WirelessEnabled"), true, true);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("WirelessHardwareEnabled"), true);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("WwanEnabled"), false, true);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("WwanHardwareEnabled"), false);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("WimaxEnabled"), false, true);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("WimaxHardwareEnabled"), false);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("ActiveConnections"), QVariant::fromValue(Paths()));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("PrimaryConnection"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("PrimaryConnectionType"), QString());
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("Metered"), uint(0));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("ActivatingConnection"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("Startup"), false);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("Version"), QStringLiteral("1.52.0"));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("Capabilities"), QVariant::fromValue(UIntList()));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("State"), uint(20));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("Connectivity"), uint(1));
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("ConnectivityCheckAvailable"), false);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("ConnectivityCheckEnabled"), false);
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("ConnectivityCheckUri"), QString());
        put(PATH_MANAGER, IF_MANAGER, QStringLiteral("GlobalDnsConfiguration"), QVariantMap());
        // Settings
        put(PATH_SETTINGS, IF_SETTINGS, QStringLiteral("Connections"), QVariant::fromValue(Paths{P(PATH_SETTINGS_CONN)}));
        put(PATH_SETTINGS, IF_SETTINGS, QStringLiteral("Hostname"), QSysInfo::machineHostName());
        put(PATH_SETTINGS, IF_SETTINGS, QStringLiteral("CanModify"), false);
        put(PATH_SETTINGS_CONN, IF_SETCONN, QStringLiteral("Unsaved"), false);
        // Agent manager (methods only)
        nodes[PATH_AGENT].ifaces[IF_AGENT];
        // Device
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Udi"), QStringLiteral("/sys/devices/virtual/net/wlan0"));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Interface"), QStringLiteral("wlan0"));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("IpInterface"), QStringLiteral("wlan0"));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Driver"), QStringLiteral("wasm_net"));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("DriverVersion"), QStringLiteral("1"));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("FirmwareVersion"), QString());
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Capabilities"), uint(3));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Ip4Address"), uint(0));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("State"), uint(30));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("StateReason"), QVariant::fromValue(StateReason{30, 0}));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("ActiveConnection"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Ip4Config"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Dhcp4Config"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Ip6Config"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Dhcp6Config"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Managed"), true);
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Autoconnect"), true);
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("FirmwareMissing"), false);
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("NmPluginMissing"), false);
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("DeviceType"), uint(2));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("AvailableConnections"), QVariant::fromValue(Paths()));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("PhysicalPortId"), QString());
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Mtu"), info.mtu);
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Metered"), uint(0));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("LldpNeighbors"), QVariant::fromValue(VarMapList()));
        put(PATH_DEVICE, IF_DEVICE, QStringLiteral("Real"), true);
        put(PATH_DEVICE, IF_WIRELESS, QStringLiteral("HwAddress"), info.mac);
        put(PATH_DEVICE, IF_WIRELESS, QStringLiteral("PermHwAddress"), info.mac);
        put(PATH_DEVICE, IF_WIRELESS, QStringLiteral("Mode"), uint(2));
        put(PATH_DEVICE, IF_WIRELESS, QStringLiteral("Bitrate"), uint(0));
        put(PATH_DEVICE, IF_WIRELESS, QStringLiteral("AccessPoints"), QVariant::fromValue(Paths()));
        put(PATH_DEVICE, IF_WIRELESS, QStringLiteral("ActiveAccessPoint"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_DEVICE, IF_WIRELESS, QStringLiteral("WirelessCapabilities"), uint(0));
        put(PATH_DEVICE, IF_WIRELESS, QStringLiteral("LastScan"), qint64(0));
        // Traffic: the interface's real counters (a client asks for them with RefreshRateMs)
        put(PATH_DEVICE, IF_STATS, QStringLiteral("RefreshRateMs"), uint(0), true);
        put(PATH_DEVICE, IF_STATS, QStringLiteral("TxBytes"), quint64(info.tx));
        put(PATH_DEVICE, IF_STATS, QStringLiteral("RxBytes"), quint64(info.rx));
    }

    // The nodes that exist only while the relay is up: the access point, the active connection and the address configuration.
    void fillUpNodes()
    {
        info = readNetInfo();
        put(PATH_AP, IF_AP, QStringLiteral("Flags"), uint(0)); // open: the relay has no password
        put(PATH_AP, IF_AP, QStringLiteral("WpaFlags"), uint(0));
        put(PATH_AP, IF_AP, QStringLiteral("RsnFlags"), uint(0));
        put(PATH_AP, IF_AP, QStringLiteral("Ssid"), SSID.toUtf8());
        put(PATH_AP, IF_AP, QStringLiteral("Frequency"), uint(2437));
        put(PATH_AP, IF_AP, QStringLiteral("HwAddress"), QStringLiteral("02:52:56:00:00:01"));
        put(PATH_AP, IF_AP, QStringLiteral("Mode"), uint(2));
        put(PATH_AP, IF_AP, QStringLiteral("MaxBitrate"), uint(0));
        put(PATH_AP, IF_AP, QStringLiteral("Strength"), QVariant::fromValue<uchar>(100));
        put(PATH_AP, IF_AP, QStringLiteral("LastSeen"), int(uptimeSeconds()));
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Connection"), QVariant::fromValue(P(PATH_SETTINGS_CONN)));
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("SpecificObject"), QVariant::fromValue(P(PATH_AP)));
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Id"), SSID);
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Uuid"), UUID);
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Type"), QStringLiteral("802-11-wireless"));
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Devices"), QVariant::fromValue(Paths{P(PATH_DEVICE)}));
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("State"), uint(2)); // ACTIVATED
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Default"), true);
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Ip4Config"), QVariant::fromValue(P(PATH_IP4)));
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Dhcp4Config"), QVariant::fromValue(P(PATH_DHCP4)));
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Default6"), false);
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Ip6Config"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Dhcp6Config"), QVariant::fromValue(P(PATH_NONE)));
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Vpn"), false);
        put(PATH_ACTIVE, IF_ACTIVE, QStringLiteral("Master"), QVariant::fromValue(P(PATH_NONE)));
        UIntListList addrs;
        VarMapList addrData;
        if (info.hasAddress()) {
            addrs << UIntList{info.addr, info.prefix, info.gateway};
            addrData << QVariantMap{{QStringLiteral("address"), dotted(info.addr)}, {QStringLiteral("prefix"), uint(info.prefix)}};
        }
        put(PATH_IP4, IF_IP4, QStringLiteral("Addresses"), QVariant::fromValue(addrs));
        put(PATH_IP4, IF_IP4, QStringLiteral("AddressData"), QVariant::fromValue(addrData));
        put(PATH_IP4, IF_IP4, QStringLiteral("Gateway"), info.gateway ? dotted(info.gateway) : QString());
        put(PATH_IP4, IF_IP4, QStringLiteral("Routes"), QVariant::fromValue(UIntListList()));
        put(PATH_IP4, IF_IP4, QStringLiteral("RouteData"), QVariant::fromValue(VarMapList()));
        put(PATH_IP4, IF_IP4, QStringLiteral("Nameservers"), QVariant::fromValue(info.dns));
        put(PATH_IP4, IF_IP4, QStringLiteral("Domains"), QStringList());
        put(PATH_IP4, IF_IP4, QStringLiteral("Searches"), QStringList());
        put(PATH_IP4, IF_IP4, QStringLiteral("DnsOptions"), QStringList());
        put(PATH_IP4, IF_IP4, QStringLiteral("DnsPriority"), int(0));
        put(PATH_IP4, IF_IP4, QStringLiteral("WinsServers"), QVariant::fromValue(UIntList()));
        QVariantMap opts{{QStringLiteral("ip_address"), info.hasAddress() ? dotted(info.addr) : QString()},
                         {QStringLiteral("routers"), info.gateway ? dotted(info.gateway) : QString()}};
        put(PATH_DHCP4, IF_DHCP4, QStringLiteral("Options"), opts);
    }

    // The state: up = the relay is connected (a frame of the page said so, lately).
    void apply(bool nowUp, bool first)
    {
        if (!first && nowUp == up)
            return;
        const bool was = up;
        up = nowUp;
        vlog(QStringLiteral("state: %1").arg(up ? "connected (rvRelay)" : "disconnected"));
        const QStringList upNodes{PATH_AP, PATH_ACTIVE, PATH_IP4, PATH_DHCP4};
        if (up) {
            // build first, so a client that reacts to the first signal finds everything
            fillUpNodes();
            for (const QString &p : upNodes)
                announce(p, true);
            setProp(PATH_DEVICE, IF_WIRELESS, QStringLiteral("AccessPoints"), QVariant::fromValue(Paths{P(PATH_AP)}));
            setProp(PATH_DEVICE, IF_WIRELESS, QStringLiteral("ActiveAccessPoint"), QVariant::fromValue(P(PATH_AP)));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("ActiveConnection"), QVariant::fromValue(P(PATH_ACTIVE)));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("Ip4Config"), QVariant::fromValue(P(PATH_IP4)));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("Dhcp4Config"), QVariant::fromValue(P(PATH_DHCP4)));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("Ip4Address"), info.addr);
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("AvailableConnections"), QVariant::fromValue(Paths{P(PATH_SETTINGS_CONN)}));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("State"), uint(100));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("StateReason"), QVariant::fromValue(StateReason{100, 0}));
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("ActiveConnections"), QVariant::fromValue(Paths{P(PATH_ACTIVE)}));
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("PrimaryConnection"), QVariant::fromValue(P(PATH_ACTIVE)));
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("PrimaryConnectionType"), QStringLiteral("802-11-wireless"));
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("State"), uint(70));
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("Connectivity"), uint(4));
            if (!first) {
                flush();
                signal(PATH_DEVICE, IF_WIRELESS, QStringLiteral("AccessPointAdded"), {QVariant::fromValue(P(PATH_AP))});
                signal(PATH_DEVICE, IF_DEVICE, QStringLiteral("StateChanged"), {uint(100), uint(30), uint(0)});
                signal(PATH_MANAGER, IF_MANAGER, QStringLiteral("StateChanged"), {uint(70)});
            }
        } else {
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("State"), uint(20));
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("Connectivity"), uint(1));
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("ActiveConnections"), QVariant::fromValue(Paths()));
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("PrimaryConnection"), QVariant::fromValue(P(PATH_NONE)));
            setProp(PATH_MANAGER, IF_MANAGER, QStringLiteral("PrimaryConnectionType"), QString());
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("State"), uint(30));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("StateReason"), QVariant::fromValue(StateReason{30, first ? 0u : 36u})); // 36: carrier changed
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("ActiveConnection"), QVariant::fromValue(P(PATH_NONE)));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("Ip4Config"), QVariant::fromValue(P(PATH_NONE)));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("Dhcp4Config"), QVariant::fromValue(P(PATH_NONE)));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("Ip4Address"), uint(0));
            setProp(PATH_DEVICE, IF_DEVICE, QStringLiteral("AvailableConnections"), QVariant::fromValue(Paths()));
            setProp(PATH_DEVICE, IF_WIRELESS, QStringLiteral("AccessPoints"), QVariant::fromValue(Paths()));
            setProp(PATH_DEVICE, IF_WIRELESS, QStringLiteral("ActiveAccessPoint"), QVariant::fromValue(P(PATH_NONE)));
            if (!first) {
                flush();
                signal(PATH_DEVICE, IF_WIRELESS, QStringLiteral("AccessPointRemoved"), {QVariant::fromValue(P(PATH_AP))});
                signal(PATH_DEVICE, IF_DEVICE, QStringLiteral("StateChanged"), {uint(30), uint(100), uint(36)});
                signal(PATH_MANAGER, IF_MANAGER, QStringLiteral("StateChanged"), {uint(20)});
            }
            for (const QString &p : upNodes)
                announce(p, false);
        }
        if (first)
            changed.clear();
        Q_UNUSED(was)
    }

    // A node of the up-only set comes or goes (ObjectManager signals, and the node table).
    void announce(const QString &path, bool add)
    {
        if (!add) {
            const auto n = nodes.take(path);
            if (!n.ifaces.isEmpty())
                signal(PATH_OBJMGR, IF_OBJMGR, QStringLiteral("InterfacesRemoved"), {QVariant::fromValue(P(path)), QVariant(QStringList(n.ifaces.keys()))});
            return;
        }
        VarMapMap im;
        const auto n = nodes.value(path);
        for (auto i = n.ifaces.constBegin(); i != n.ifaces.constEnd(); ++i)
            im.insert(i.key(), propMap(*i));
        signal(PATH_OBJMGR, IF_OBJMGR, QStringLiteral("InterfacesAdded"), {QVariant::fromValue(P(path)), QVariant::fromValue(im)});
    }

    void onTick()
    {
        if (up && (!haveFrame || lastFrame.hasExpired(180000))) {
            vlog(QStringLiteral("no frame for 3 minutes: relay unavailable"));
            haveFrame = false;
            relayUp = false;
            apply(false, false);
        }
        // the interface's counters, for a client that asked (RefreshRateMs > 0)
        auto d = nodes.find(PATH_DEVICE);
        if (d != nodes.end() && d->ifaces[IF_STATS].props.value(QStringLiteral("RefreshRateMs")).toUInt() > 0 && statsTick.hasExpired(
                d->ifaces[IF_STATS].props.value(QStringLiteral("RefreshRateMs")).toUInt())) {
            statsTick.restart();
            const NetInfo n = readNetInfo();
            setProp(PATH_DEVICE, IF_STATS, QStringLiteral("TxBytes"), quint64(n.tx));
            setProp(PATH_DEVICE, IF_STATS, QStringLiteral("RxBytes"), quint64(n.rx));
            flush();
        }
    }

    QDBusConnection bus;
    QMap<QString, Node> nodes;
    QSet<QString> nodeCandidates;
    QMap<QPair<QString, QString>, QVariantMap> changed;
    NetInfo info;
    bool up = false, relayUp = false, haveFrame = false;
    QElapsedTimer lastFrame, statsTick;
    QTimer tick;
    uint started = 0;
};

// The page's status frames: an AF_PACKET socket for Ethertype 0x88B5 on every interface.
class FrameListener : public QObject
{
public:
    FrameListener(Service *s)
        : service(s)
    {
        fd = ::socket(AF_PACKET, SOCK_RAW | SOCK_CLOEXEC | SOCK_NONBLOCK, htons(0x88B5));
        if (fd < 0) {
            fprintf(stderr, "nq-networkmanager: no packet socket (%s): the relay will show as disconnected\n", strerror(errno));
            return;
        }
        notifier = new QSocketNotifier(fd, QSocketNotifier::Read, this);
        connect(notifier, &QSocketNotifier::activated, this, [this] {
            unsigned char buf[2048];
            for (;;) {
                const ssize_t n = ::recv(fd, buf, sizeof buf, 0);
                if (n < 0)
                    break;
                // dst(6) src(6) type(2) "RVNET1" state
                if (n >= 21 && memcmp(buf + 14, "RVNET1", 6) == 0 && buf[6] == 0x02 && buf[7] == 0x52 && buf[8] == 0x56)
                    service->frame(buf[20]);
            }
        });
    }
    ~FrameListener() override
    {
        if (fd >= 0)
            ::close(fd);
    }

private:
    Service *service;
    int fd = -1;
    QSocketNotifier *notifier = nullptr;
};
} // namespace

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    verbose = qEnvironmentVariableIntValue("NQ_NM_VERBOSE") != 0;
    const bool sessionBus = qEnvironmentVariable("NQ_NM_BUS") == QLatin1String("session");
    QDBusConnection bus = sessionBus ? QDBusConnection::sessionBus() : QDBusConnection::systemBus();
    if (!bus.isConnected()) {
        fprintf(stderr, "nq-networkmanager: no %s bus\n", sessionBus ? "session" : "system");
        return 1;
    }
    Service service(bus);
    if (!bus.registerService(NM)) {
        fprintf(stderr, "nq-networkmanager: org.freedesktop.NetworkManager is taken\n");
        return 1;
    }
    FrameListener frames(&service);
    vlog(QStringLiteral("running on the %1 bus").arg(sessionBus ? "session" : "system"));
    return app.exec();
}

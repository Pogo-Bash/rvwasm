#!/bin/bash
# plasmashell linked again with what this tree has added to plasma-workspace-extra.cmake, the QML modules of qml-extra/ and the static
# plugins of the other build trees (KWallet, NetworkManagerQt, plasma-nm-parts ...), WITHOUT touching sysroot/usr/bin/plasmashell (the nativeqt
# branch's, on the release disk): the result is copied to $OUT (default ~/rvwasm/nqs-plasma/plasmashell), for the nqs disk (/opt/nq-shared/plasma).
#   run in the build VM:  ~/wt/bulknative/nativeqt/run/relink-bulk.sh      (log: ~/rvwasm/nativeqt/logs/relink-bulk.log)
set -e
T=$(cd "$(dirname "$0")/.." && pwd)
. $T/env.sh
OUT=${OUT:-$HOME/rvwasm/nq-bundle-bulk}   # (tools/nq-bundle.sh's layout: plasmashell, share/, info.txt: what build-nqs-image.sh puts in /opt/nq-shared/plasma)
BK=$NQ_BUILD/kf-plasma-workspace/bin/plasmashell.before-bulk
[ -e $BK ] || cp $NQ_BUILD/kf-plasma-workspace/bin/plasmashell $BK
t0=$(date +%s)
# 1. the QML import scan: Debian's Plasma QML and ours (qml-extra), as run/overnight.sh makes it
Q=$NQ_BUILD/nq-qml-scan
rm -rf $Q && mkdir -p $Q
(cd $HOME/rvwasm/debian-root-kde && find usr/share/plasma usr/lib/riscv64-linux-gnu/qt6/qml/org/kde \( -name '*.qml' -o -name '*.js' -o -name qmldir \) | cpio -pdm --quiet $Q)
cp $T/qml-extra/*.qml $Q/
# (plasma-nm's applet, when built: its QML is scanned too, so that its modules are linked)
[ -d $NQ_SRC/plasma-nm/applet/contents ] && [ -e $NQ_BUILD/kf-plasma-nm-parts/.nq-installed ] && { mkdir -p $Q/plasma-nm && cp -r $NQ_SRC/plasma-nm/applet/contents $Q/plasma-nm/; }
# 2. the static plugins of every build tree, as the overnight build's step plasmashell-plugins-2
python3 $T/static-plugins.py $NQ_BUILD/nq-plasmashell-plugins.cmake plasmashell \
	$(ls -d $NQ_BUILD/kf-* | grep -v 'kf-plasma-workspace\|kf-extra-cmake-modules\|kf-kactivitymanagerd' | tr '\n' ' ') \
	archives:$NQ_BUILD/kf-plasma-workspace $(for l in KF6Bookmarks KF6KIOFileWidgets KF6KIOWidgets KF6Solid KF6Completion KF6JobWidgets KF6ItemViews KF6XmlGui KF6ConfigWidgets KF6IconThemes KF6WidgetsAddons KF6Service QCoro6DBus QCoro6Core lzma bz2 zstd; do printf "lib:%s " $l; done)
# 3. configure again with the cache it has (this tree's cmake files, the new scan: not build-kf.sh, whose install step would overwrite
#    sysroot/usr/bin/plasmashell) and link
cmake -S $NQ_SRC/plasma-workspace -B $NQ_BUILD/kf-plasma-workspace -DNQ_CMAKE_DIR=$T -DNQ_QML_SCAN=$Q -DNQ_STATIC_PLUGINS=$NQ_BUILD/nq-plasmashell-plugins.cmake > $NQ_BUILD/kf-plasma-workspace/reconfigure-bulk.log 2>&1 || { tail -30 $NQ_BUILD/kf-plasma-workspace/reconfigure-bulk.log; exit 1; }
ninja -j${NQ_JOBS:-6} -C $NQ_BUILD/kf-plasma-workspace bin/plasmashell
# the bundle: share/ as tools/nq-bundle.sh makes it (what the sysroot has of share/plasma and share/icons that Debian's root has not, plus the overrides),
# with this link's plasmashell instead of the sysroot's
REPO=$(cd $T/.. && pwd)
NQ_INFO="bulknative $(git -C $REPO rev-parse --short HEAD 2> /dev/null || echo unknown) plasmashell of $(date '+%F %R')" bash $REPO/tools/nq-bundle.sh $NQ_SYSROOT $REPO/tools/x/nq-share $OUT
install -m 755 $NQ_BUILD/kf-plasma-workspace/bin/plasmashell $OUT/plasmashell
ls -la $OUT/plasmashell
echo "relink-bulk: $(( $(date +%s) - t0 )) s"

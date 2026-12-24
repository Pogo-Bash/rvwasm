#!/bin/bash
# AVIF for the native nqs apps: dav1d 1.5.1 (the AV1 decoder, meson, no assembly), libavif 1.2.1 (cmake), and KImageFormats' `kimg_avif` Qt image plugin
# (build-kf-shared.sh kimageformats), all SHARED into sysroot-shared. Why: Global Themes ship their preview as AVIF under a .png name
# (Catppuccin Mocha: previews/preview.png is "ftypavif"); native System Settings showed a blank tile. Debian's Qt reads it through KImageFormats + libavif.
#   shared/build-avif-shared.sh            (run through shared/in-container.sh: the sources are checked on the host before, no network in the build)
# Sources (src-shared/dl, put there and checked by shared/fetch-avif.sh on the host): dav1d-1.5.1.tar.xz sha256 401813f1... (download.videolan.org's .sha256),
# libavif-1.2.1.tar.gz sha256 9c859c7c... (GitHub's release archive = Debian's libavif_1.2.1.orig.tar.gz and its .dsc).
set -e
. "$(dirname "$0")/env.sh"
export NQ_LAUNCHER=${NQ_LAUNCHER-ccache}
SRC=$NQ/src-shared
DL=$SRC/dl
L=$NQ_SYSROOT/usr
opt=${NQ_KDE_OPT:--O2}
unpack() {   # NAME TARBALL SHA256
	local n=$1 t=$2 sum=$3
	[ -d $SRC/$n ] && return
	[ "$(sha256sum $DL/$t | cut -d' ' -f1)" = "$sum" ] || { echo "build-avif-shared: $t does not match its sha256" >&2; exit 1; }
	mkdir -p $SRC/$n && tar xf $DL/$t -C $SRC/$n --strip-components=1
}
unpack dav1d dav1d-1.5.1.tar.xz 401813f1f89fa8fd4295805aa5284d9aed9bc7fc1fdbe554af4292f64cbabe21
unpack libavif libavif-1.2.1.tar.gz 9c859c7c12ccb0f407511bfe303e6a7247f5f6738f54852662c6df8048daddf4

# --- dav1d (meson; shared side module by nqs-clang -shared)
B=$NQ/build-shared/dav1d
if [ ! -e $B/.nq-installed ] || [ -n "$NQ_REDO" ]; then
	CROSS=$NQ/build-shared/meson-cross-shared.ini
	cat > $CROSS <<EOT
[binaries]
c = '$NQS_TREE/bin/nqs-clang'
cpp = '$NQS_TREE/bin/nqs-clang++'
ar = '$NQ_LLVM/llvm-ar'
ranlib = '$NQ_LLVM/llvm-ranlib'
strip = '$NQ_LLVM/llvm-strip'
nm = '$NQ_LLVM/llvm-nm'
pkg-config = 'pkg-config'
[properties]
sys_root = '$NQ_SYSROOT'
pkg_config_libdir = ['$L/lib/pkgconfig', '$L/share/pkgconfig']
[built-in options]
c_args = ['$opt', '-DNDEBUG', '-fPIC']
[host_machine]
system = 'linux'
cpu_family = 'wasm64'
cpu = 'wasm64'
endian = 'little'
EOT
	rm -rf $B
	meson setup $B $SRC/dav1d --cross-file $CROSS --prefix=/usr --libdir=lib -Ddefault_library=shared -Denable_asm=false -Denable_tools=false \
		-Denable_tests=false -Denable_examples=false -Denable_docs=false -Dbuildtype=release
	ninja -C $B -j$NQ_JOBS
	DESTDIR=$NQ_SYSROOT meson install -C $B --no-rebuild > $B/install.log
	touch $B/.nq-installed
fi
echo "dav1d: $(ls -la $L/lib/libdav1d.so* | head -1)"

# --- libavif (cmake, the shared toolchain; dav1d found by pkg-config)
B=$NQ/build-shared/libavif
if [ ! -e $B/.nq-installed ] || [ -n "$NQ_REDO" ]; then
	rm -rf $B
	cmake -S $SRC/libavif -B $B -G Ninja -DCMAKE_TOOLCHAIN_FILE=$NQ_SYSROOT/usr/lib/cmake/Qt6/qt.toolchain.cmake -DQT_HOST_PATH=$NQ/host \
		-DBUILD_SHARED_LIBS=ON -DAVIF_CODEC_DAV1D=SYSTEM -DAVIF_CODEC_AOM=OFF -DAVIF_CODEC_LIBGAV1=OFF -DAVIF_CODEC_RAV1E=OFF -DAVIF_CODEC_SVT=OFF \
		-DAVIF_LIBYUV=OFF -DAVIF_LIBSHARPYUV=OFF -DAVIF_JPEG=OFF -DAVIF_ZLIBPNG=OFF -DAVIF_BUILD_APPS=OFF -DAVIF_BUILD_TESTS=OFF -DAVIF_BUILD_EXAMPLES=OFF \
		-DAVIF_BUILD_MAN_PAGES=OFF -DCMAKE_INSTALL_PREFIX=/usr -DCMAKE_STAGING_PREFIX=$L -DCMAKE_BUILD_TYPE=None -DCMAKE_SKIP_RPATH=ON \
		-DCMAKE_C_FLAGS="$opt -DNDEBUG" -DCMAKE_CXX_FLAGS="$opt -DNDEBUG"
	ninja -C $B -j$NQ_JOBS
	ninja -C $B install > $B/install.log
	touch $B/.nq-installed
fi
echo "libavif: $(ls -la $L/lib/libavif.so* | head -1)"
# --- KImageFormats (all its plugins; the image takes kimg_avif only)
NQS_KF_EXTRA="-DKIMAGEFORMATS_HEIF=OFF -DKIMAGEFORMATS_JXL=OFF -DKIMAGEFORMATS_JXR=OFF -DKIMAGEFORMATS_DDS=ON" $NQS_TREE/build-kf-shared.sh kimageformats
ls -la $L/lib/qt6/plugins/imageformats/ | grep -i "kimg_avif"

#!/bin/bash
# The sources build-avif-shared.sh needs, on the HOST (the build itself has no network): downloaded into $NQ/src-shared/dl and checked against the
# published checksums BEFORE anything is extracted:
#   dav1d-1.5.1.tar.xz   https://download.videolan.org/pub/videolan/dav1d/1.5.1/ (the .sha256 there)
#   libavif-1.2.1.tar.gz https://github.com/AOMediaCodec/libavif/releases (tag v1.2.1) = Debian's libavif_1.2.1.orig.tar.gz (sha256 in its .dsc)
set -e
. "$(dirname "$0")/env.sh"
DL=$NQ/src-shared/dl
mkdir -p $DL
get() { # FILE URL SHA256
	[ -s $DL/$1 ] || curl -sfL -o $DL/$1 "$2"
	[ "$(sha256sum $DL/$1 | cut -d' ' -f1)" = "$3" ] || { echo "fetch-avif: $1 does not match $3; removed" >&2; rm -f $DL/$1; exit 1; }
	echo "fetch-avif: $1 ok"
}
get dav1d-1.5.1.tar.xz https://download.videolan.org/pub/videolan/dav1d/1.5.1/dav1d-1.5.1.tar.xz 401813f1f89fa8fd4295805aa5284d9aed9bc7fc1fdbe554af4292f64cbabe21
get libavif-1.2.1.tar.gz https://github.com/AOMediaCodec/libavif/archive/refs/tags/v1.2.1.tar.gz 9c859c7c12ccb0f407511bfe303e6a7247f5f6738f54852662c6df8048daddf4

#!/bin/bash
# Run a command of a third-party build inside the rvwasm-build container (run in the build VM):
#   shared/in-container.sh COMMAND [ARGS...]
# Why: the build VM (Lima, OrbStack) can see the owner's home and, on OrbStack, the whole Mac's /Users; a third-party configure/CMake/make
# script must not be able to read keys, tokens or credentials. The container gets ONLY: the nativeqt tree (sources, build dirs, sysroots,
# host tools), the LLVM toolchain (read-only), the script tree(s) the sysroots' toolchain files name (read-only), the patches (read-only),
# at their own absolute paths so nothing baked into the CMake caches changes. No $HOME contents, no /Users, no docker socket, no network
# (sources are downloaded and checked on the host before the build). Runs as the caller's uid/gid, no sudo, no extra capabilities.
#   NQC_NET=1    give the container the network (never needed for a build)
#   NQC_RW       more directories to mount writable (space separated absolute paths), e.g. a scratch copy of tests/wasmdyn
#   NQC_IMAGE    the image (default rvwasm-build-nq: container/Dockerfile = rvwasm-build + gettext)
#   NQC_TREE     the script tree to mount and run from (default: the repo's native/ this script is in)
set -e
H=${NQC_HOME:-$HOME}
TREE=${NQC_TREE:-$(cd "$(dirname "$0")/.." && pwd)}
PAT=$TREE/patches
args=(--rm --entrypoint "" --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges
	--network "$([ -n "$NQC_NET" ] && echo bridge || echo none)"
	-e HOME=$H -e NQ_LAUNCHER= -e NQ_JOBS=${NQ_JOBS:-6}
	-v $H/rvwasm/nativeqt:$H/rvwasm/nativeqt
	-v $H/rvwasm/linux-wasm/workspace/install/llvm:$H/rvwasm/linux-wasm/workspace/install/llvm:ro
	-v $TREE:$TREE:ro -v $PAT:$PAT:ro
	-w $H/rvwasm/nativeqt)
for d in $NQC_RW; do args+=(-v $d:$d); done
# (sudo drops the environment: the build variables are handed over by value)
for v in NQ_REDO NQS_KF_EXTRA NQ_KDE_OPT NQS_NINJA_K NQ_KNS_PARALLEL; do [ -n "${!v}" ] && args+=(-e "$v=${!v}"); done
# the script trees the sysroots' toolchain files name (qt.toolchain.cmake: wt/nqshared/shared/toolchain.cmake)
for t in $H/wt/nqshared $H/wt/nativeqt; do [ -d $t ] && [ $t != $TREE ] && args+=(-v $t:$t:ro); done
exec sudo docker run "${args[@]}" ${NQC_IMAGE:-rvwasm-build-nq:latest} "$@"

#!/bin/sh
# patch-nqs-image.sh OLD.ext4 NEW.ext4 PATH=FILE[:MODE]... : a copy of an nqs disk image with files added or replaced, everything else in
# it at the same place, so that few of its pieces change (a full build-nqs-image.sh run lays the disk out again). Same time stamps and owner as the
# build's, share/nqs/files.txt brought up to date. PATH is from the disk's root, e.g. usr/lib/libexec/kactivitymanagerd=/tmp/kactivitymanagerd:755.
# Needs debugfs (e2fsprogs). The same input gives the same image, and so the same disk id.
set -e
EPOCH=1760000000
old=$1 new=$2
shift 2
cp "$old" "$new"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export E2FSPROGS_FAKE_TIME=$EPOCH
debugfs -R "dump /share/nqs/files.txt $T/files.txt" "$new" > /dev/null 2>&1
: > "$T/cmd"
stamp() { for t in atime ctime mtime crtime; do echo "sif \"$1\" $t $EPOCH"; done; echo "sif \"$1\" uid 0"; echo "sif \"$1\" gid 0"; }
for a in "$@"; do
	p=${a%%=*} f=${a#*=} mode=644
	case $f in *:[0-7][0-7][0-7]) mode=${f##*:} f=${f%:*} ;; esac
	d=/ rest=${p%/*}
	[ "$rest" = "$p" ] && rest=
	for part in $(echo "$rest" | tr / ' '); do
		d=$d$part
		debugfs -R "stat \"$d\"" "$new" 2> /dev/null | grep -q 'Type: directory' || { echo "patch-nqs-image: no directory $d on the disk" >&2; exit 1; }
		d=$d/
	done
	debugfs -R "stat \"/$p\"" "$new" 2> /dev/null | grep -q '^Inode' && echo "rm \"/$p\"" >> "$T/cmd"
	{ echo "write $f \"/$p\""; echo "sif \"/$p\" mode 0100$mode"; stamp "/$p"; stamp "/${p%/*}"; } >> "$T/cmd"
	grep -v "^f $p " "$T/files.txt" > "$T/new.txt" || true
	echo "f $p $(stat -c %s "$f")" >> "$T/new.txt"
	mv "$T/new.txt" "$T/files.txt"
done
LC_ALL=C sort -s -k2 -o "$T/sorted.txt" "$T/files.txt"
mv "$T/sorted.txt" "$T/files.txt"
{ echo 'rm /share/nqs/files.txt'; echo "write $T/files.txt /share/nqs/files.txt"; echo 'sif /share/nqs/files.txt mode 0100644'; stamp /share/nqs/files.txt; stamp /share/nqs; } >> "$T/cmd"
debugfs -w -f "$T/cmd" "$new" > "$T/log" 2>&1
grep -iv "^debugfs\\|^Allocated inode\\|^$" "$T/log" >&2 || true
e2fsck -fn "$new" > "$T/fsck" 2>&1 || { cat "$T/fsck" >&2; exit 1; }
sha256sum "$new"

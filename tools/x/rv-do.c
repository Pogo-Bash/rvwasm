/* rv-do: many small commands in ONE process, for the scripts that bring the machine up (tools/initramfs-init, tools/debian-enter,
 * tools/x/desktop).
 *
 * A process here is a Web Worker: 20-50 ms from the shell's spawn to its exit, whatever it does. The boot was some 90 of them
 * before the desktop script (mount, mkdir, mknod, ifconfig ... one each). The scripts collect such commands and hand them over
 * together (their function `q`, which without this program runs each of them itself, so the scripts work either way and stay the
 * one place that says what is done):
 *
 *   rv-do LINES              the commands of LINES, one per line, words split at blanks (no quoting), in order. A command that fails says
 *                            so on stderr and the next one is run, as in a shell script. Exit status: how many failed (at most 100).
 *                            The commands have busybox's names and the options the scripts use:
 *       mount [-t TYPE] [-o OPTIONS] SOURCE DIR              umount DIR          mkdir [-p] [-m MODE] DIR...    chmod MODE PATH...
 *       mknod [-m MODE] PATH b|c MAJOR MINOR                 touch FILE...       rm -f FILE...                  cp FILE FILE
 *       date -s @SECONDS     stty -F TERMINAL cols N rows N  ifconfig NAME ADDRESS [netmask MASK] up            route add default gw ADDRESS
 *     and four that are shell functions where this program is not (tools/initramfs-init):
 *       put FILE TEXT...     TEXT, as it is, into FILE       quiet COMMAND...    COMMAND, no word if it fails
 *       same_sha256 FILE SUMFILE COMMAND...                  COMMAND, if FILE's SHA-256 is the first word of SUMFILE
 *       cksum_to OUT FILE    what `cksum < FILE` prints, into OUT
 *     and one that the scripts only use where this program is:
 *       tree_sum OUT PATH... one number for all files and directories in and under the PATHs (names, sizes, modes, times of the last change;
 *                            in any order; a PATH that is not there counts as that), into OUT: is all this still as it was
 *   rv-do enter ROOT [NAME=VALUE...] -- PROGRAM [ARGUMENT...]
 *                            chroot to ROOT, go to /, and become PROGRAM with this environment and no other
 *                            (chroot + env -i in one exec, and no riscv64 `env` in between)
 *   rv-do wait SECONDS PID PATH[:PATH]...
 *                            until every PATH (one of those with a colon between them) is there (0), or PID is gone (2; PID 0: not looked at), or the time is over (1);
 *                            looks every 5 ms, where `sleep 0.1` in a loop was a process each time
 *
 * Built like tools/x/nqs-copy: tools/wasm-cc -O2 -Wall -o tools/x/rv-do tools/x/rv-do.c && llvm-strip.
 * No floating point in printf (the port's libc traps on it). */
#include <arpa/inet.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <net/route.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <time.h>
#include <unistd.h>

#define MAXWORDS 64
static int quiet;

/* A command failed: say what, with the reason errno has (if any), and count it. */
static int fail(char **w, const char *what)
{
	int e = errno;
	if (!quiet)
		fprintf(stderr, "rv-do: %s%s%s: %s%s%s\n", w[0], w[1] ? " " : "", w[1] ? w[1] : "", what ? what : "", what ? ": " : "",
			e ? strerror(e) : "not understood");
	return 1;
}

static int do_mount(char **w)
{
	static const struct { const char *name; unsigned long flag; } flags[] = {
		{ "ro", MS_RDONLY }, { "rw", 0 }, { "noatime", MS_NOATIME }, { "nodev", MS_NODEV }, { "nosuid", MS_NOSUID },
		{ "noexec", MS_NOEXEC }, { "bind", MS_BIND }, { "move", MS_MOVE }, { "remount", MS_REMOUNT },
	};
	const char *type = NULL;
	char data[256] = "";
	unsigned long f = 0;
	int i = 1;
	for (; w[i] && w[i][0] == '-'; i++) {
		if (!strcmp(w[i], "-t") && w[i + 1]) {
			type = w[++i];
		} else if (!strcmp(w[i], "-o") && w[i + 1]) {
			for (char *o = strtok(w[++i], ","); o; o = strtok(NULL, ",")) {
				size_t k = 0;
				while (k < sizeof flags / sizeof *flags && strcmp(flags[k].name, o)) k++;
				if (k < sizeof flags / sizeof *flags)
					f |= flags[k].flag;
				else  /* (the file system's own option) */
					snprintf(data + strlen(data), sizeof data - strlen(data), "%s%s", *data ? "," : "", o);
			}
		} else {
			errno = 0;
			return fail(w, w[i]);
		}
	}
	if (!w[i] || !w[i + 1] || w[i + 2]) { errno = 0; return fail(w, NULL); }
	if (mount(w[i], w[i + 1], type, f, *data ? data : NULL) < 0) return fail(w, w[i + 1]);
	return 0;
}

static int do_mkdir(char **w)
{
	int parents = 0, bad = 0, i = 1;
	long mode = -1;
	for (; w[i] && w[i][0] == '-'; i++) {
		if (!strcmp(w[i], "-p")) parents = 1;
		else if (!strcmp(w[i], "-m") && w[i + 1]) mode = strtol(w[++i], NULL, 8);
		else { errno = 0; return fail(w, w[i]); }
	}
	for (; w[i]; i++) {
		if (parents)
			for (char *s = w[i] + 1; *s; s++)
				if (*s == '/') {
					*s = 0;
					mkdir(w[i], 0777);
					*s = '/';
				}
		struct stat st;
		if (mkdir(w[i], 0777) < 0) {
			if (!(parents && errno == EEXIST && stat(w[i], &st) == 0 && S_ISDIR(st.st_mode))) bad |= fail(w, w[i]);
		} else if (mode >= 0 && chmod(w[i], mode) < 0) {
			bad |= fail(w, w[i]);
		}
	}
	return bad;
}

static int do_mknod(char **w)
{
	int i = 1, exact = 0;
	mode_t mode = 0666;
	if (w[1] && !strcmp(w[1], "-m") && w[2]) {
		mode = strtol(w[2], NULL, 8);
		exact = 1;
		i = 3;
	}
	for (int k = 0; k < 4; k++)
		if (!w[i + k]) { errno = 0; return fail(w, NULL); }
	if (mknod(w[i], mode | (w[i + 1][0] == 'b' ? S_IFBLK : S_IFCHR), makedev(atoi(w[i + 2]), atoi(w[i + 3]))) < 0) return fail(w, w[i]);
	if (exact) chmod(w[i], mode);  /* (whatever the umask) */
	return 0;
}

static int do_cp(char **w)
{
	static char buf[65536];
	struct stat st;
	if (!w[1] || !w[2] || w[3]) { errno = 0; return fail(w, NULL); }
	int in = open(w[1], O_RDONLY);
	if (in < 0 || fstat(in, &st) < 0) return fail(w, NULL);
	int out = open(w[2], O_WRONLY | O_CREAT | O_TRUNC, st.st_mode & 0777);
	if (out < 0) { fail(w, w[2]); close(in); return 1; }
	ssize_t r, bad = 0;
	while ((r = read(in, buf, sizeof buf)) > 0)
		if (write(out, buf, r) != r) { bad = 1; break; }
	if (r < 0) bad = 1;
	if (bad) fail(w, w[2]);
	close(in);
	if (close(out) < 0 && !bad) bad = fail(w, w[2]);
	return bad;
}

static int do_put(char **w, const char *text)
{
	int fd = open(w[1], O_WRONLY | O_CREAT | O_TRUNC, 0666);
	size_t n = strlen(text);
	if (fd < 0) return fail(w, NULL);
	int bad = write(fd, text, n) != (ssize_t)n;
	if (bad) fail(w, NULL);
	close(fd);
	return bad;
}

static int do_stty(char **w)
{
	struct winsize ws;
	int bad = 0;
	if (!w[1] || strcmp(w[1], "-F") || !w[2]) { errno = 0; return fail(w, NULL); }
	int fd = open(w[2], O_RDWR | O_NONBLOCK | O_NOCTTY);
	if (fd < 0) return fail(w, w[2]);
	if (ioctl(fd, TIOCGWINSZ, &ws) < 0) memset(&ws, 0, sizeof ws);
	for (int i = 3; w[i] && w[i + 1]; i += 2) {
		if (!strcmp(w[i], "cols")) ws.ws_col = atoi(w[i + 1]);
		if (!strcmp(w[i], "rows")) ws.ws_row = atoi(w[i + 1]);
	}
	if (ioctl(fd, TIOCSWINSZ, &ws) < 0) bad = fail(w, w[2]);
	close(fd);
	return bad;
}

static void address(struct sockaddr *a, const char *s)
{
	struct sockaddr_in in = { .sin_family = AF_INET };
	in.sin_addr.s_addr = inet_addr(s);
	memcpy(a, &in, sizeof in);
}

static int do_ifconfig(char **w)
{
	struct ifreq r;
	int s = socket(AF_INET, SOCK_DGRAM, 0), bad = 0;
	if (s < 0 || !w[1] || !w[2]) { if (s >= 0) { close(s); errno = 0; } return fail(w, NULL); }
	memset(&r, 0, sizeof r);
	snprintf(r.ifr_name, sizeof r.ifr_name, "%s", w[1]);
	address(&r.ifr_addr, w[2]);
	if (ioctl(s, SIOCSIFADDR, &r) < 0) bad = 1;
	for (int i = 3; !bad && w[i]; i++) {
		if (!strcmp(w[i], "netmask") && w[i + 1]) {
			address(&r.ifr_netmask, w[++i]);
			if (ioctl(s, SIOCSIFNETMASK, &r) < 0) bad = 1;
		} else if (!strcmp(w[i], "up")) {
			if (ioctl(s, SIOCGIFFLAGS, &r) < 0) bad = 1;
			r.ifr_flags |= IFF_UP | IFF_RUNNING;
			if (!bad && ioctl(s, SIOCSIFFLAGS, &r) < 0) bad = 1;
		}
	}
	if (bad) fail(w, NULL);
	close(s);
	return bad;
}

static int do_route(char **w)
{
	struct rtentry rt;
	if (!w[1] || !w[2] || !w[3] || !w[4] || strcmp(w[1], "add") || strcmp(w[2], "default") || strcmp(w[3], "gw")) { errno = 0; return fail(w, NULL); }
	int s = socket(AF_INET, SOCK_DGRAM, 0);
	if (s < 0) return fail(w, NULL);
	memset(&rt, 0, sizeof rt);
	address(&rt.rt_dst, "0.0.0.0");
	address(&rt.rt_genmask, "0.0.0.0");
	address(&rt.rt_gateway, w[4]);
	rt.rt_flags = RTF_UP | RTF_GATEWAY;
	int bad = ioctl(s, SIOCADDRT, &rt) < 0;
	if (bad) fail(w, w[4]);
	close(s);
	return bad;
}

/* SHA-256 (FIPS 180-4) of a file, as lower-case hex. */
static int sha256(const char *path, char *hex)
{
	static const uint32_t K[64] = {
		0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74,
		0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d,
		0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e,
		0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5,
		0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2 };
	uint32_t h[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19 };
	unsigned char b[64];
	uint64_t total = 0;
	int last = 0, marked = 0;
	int fd = open(path, O_RDONLY);
	if (fd < 0) return -1;
	while (!last) {
		size_t n = 0;
		ssize_t r = 0;
		while (n < 64 && (r = read(fd, b + n, 64 - n)) > 0) n += r;
		if (r < 0) { close(fd); return -1; }
		total += n;
		if (n < 64) {
			if (!marked) { b[n++] = 0x80; marked = 1; }
			if (n > 56) {
				memset(b + n, 0, 64 - n);
			} else {
				memset(b + n, 0, 56 - n);
				for (int i = 0; i < 8; i++) b[56 + i] = (total * 8) >> (56 - 8 * i);
				last = 1;
			}
		}
		uint32_t m[64], v[8];
		for (int i = 0; i < 16; i++) m[i] = (uint32_t)b[4 * i] << 24 | b[4 * i + 1] << 16 | b[4 * i + 2] << 8 | b[4 * i + 3];
#define R(x, n) ((x) >> (n) | (x) << (32 - (n)))
		for (int i = 16; i < 64; i++)
			m[i] = m[i - 16] + m[i - 7] + (R(m[i - 15], 7) ^ R(m[i - 15], 18) ^ m[i - 15] >> 3) + (R(m[i - 2], 17) ^ R(m[i - 2], 19) ^ m[i - 2] >> 10);
		memcpy(v, h, sizeof v);
		for (int i = 0; i < 64; i++) {
			uint32_t t1 = v[7] + (R(v[4], 6) ^ R(v[4], 11) ^ R(v[4], 25)) + ((v[4] & v[5]) ^ (~v[4] & v[6])) + K[i] + m[i];
			uint32_t t2 = (R(v[0], 2) ^ R(v[0], 13) ^ R(v[0], 22)) + ((v[0] & v[1]) ^ (v[0] & v[2]) ^ (v[1] & v[2]));
			memmove(v + 1, v, 7 * sizeof *v);
			v[4] += t1;
			v[0] = t1 + t2;
		}
		for (int i = 0; i < 8; i++) h[i] += v[i];
	}
	close(fd);
	for (int i = 0; i < 8; i++) sprintf(hex + 8 * i, "%08x", h[i]);
	return 0;
}

static int run(char **w, int n, const char *line);

static int do_same(char **w, int n, const char *line)
{
	char have[65], want[65] = "";
	if (n < 4) { errno = 0; return fail(w, NULL); }
	int fd = open(w[2], O_RDONLY);
	if (fd < 0) return 0;
	ssize_t r = read(fd, want, 64);
	close(fd);
	if (r != 64 || sha256(w[1], have) < 0 || memcmp(have, want, 64)) return 0;  /* (another version of the file: left alone) */
	return run(w + 3, n - 3, line);
}

/* cksum's CRC (POSIX), one more piece of it. */
static uint32_t crc(uint32_t c, const void *data, size_t n)
{
	static uint32_t t[256];
	const unsigned char *b = data;
	for (int i = 0; i < 256 && !t[1]; i++) {
		uint32_t x = (uint32_t)(255 - i) << 24;
		for (int k = 0; k < 8; k++) x = x << 1 ^ (x >> 31 ? 0x04c11db7 : 0);
		t[255 - i] = x;
	}
	while (n--) c = c << 8 ^ t[(c >> 24 ^ *b++) & 255];
	return c;
}

/* What `cksum < FILE` prints, "CRC SIZE". */
static int do_cksum(char **w)
{
	static unsigned char buf[65536];
	char text[64];
	uint32_t c = 0;
	uint64_t size = 0;
	ssize_t r;
	if (!w[1] || !w[2]) { errno = 0; return fail(w, NULL); }
	int fd = open(w[2], O_RDONLY);
	if (fd < 0) return fail(w, w[2]);
	while ((r = read(fd, buf, sizeof buf)) > 0) {
		c = crc(c, buf, r);
		size += r;
	}
	close(fd);
	for (uint64_t n = size; n; n >>= 8) {
		unsigned char b = n;
		c = crc(c, &b, 1);
	}
	snprintf(text, sizeof text, "%lu %lu\n", (unsigned long)(uint32_t)~c, (unsigned long)size);
	return do_put(w, text);
}

/* The entries of a tree, each its own CRC, added up (so the order a directory gives them in does not count). */
static void tree_sum(const char *path, uint64_t *sum, long *count)
{
	struct stat st;
	char line[128];
	if (lstat(path, &st) < 0) memset(&st, 0, sizeof st);
	snprintf(line, sizeof line, "|%lo|%lld|%lld", (unsigned long)st.st_mode, S_ISDIR(st.st_mode) ? 0LL : (long long)st.st_size, (long long)st.st_mtime);
	*sum += crc(crc(0, path, strlen(path)), line, strlen(line));
	++*count;
	DIR *d = S_ISDIR(st.st_mode) ? opendir(path) : NULL;
	for (struct dirent *e; d && (e = readdir(d));) {
		if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
		size_t n = strlen(path) + strlen(e->d_name) + 2;
		char *p = malloc(n);  /* (not on the stack: this recurses) */
		snprintf(p, n, "%s/%s", path, e->d_name);
		tree_sum(p, sum, count);
		free(p);
	}
	if (d) closedir(d);
}

static int do_tree_sum(char **w)
{
	uint64_t sum = 0;
	long count = 0;
	char text[64];
	if (!w[1] || !w[2]) { errno = 0; return fail(w, NULL); }
	for (int i = 2; w[i]; i++) tree_sum(w[i], &sum, &count);
	snprintf(text, sizeof text, "%llx %ld\n", (unsigned long long)sum, count);
	return do_put(w, text);
}

/* One command, its words in w[0..n-1] (w[n] is NULL); line: the text after its first two words, unsplit (put). */
static int run(char **w, int n, const char *line)
{
	const char *c = w[0];
	int bad = 0;
	if (!strcmp(c, "quiet") && n > 1) {
		int before = quiet;
		quiet = 1;
		run(w + 1, n - 1, line);
		quiet = before;
		return 0;
	}
	if (!strcmp(c, "same_sha256")) return do_same(w, n, line);
	if (!strcmp(c, "cksum_to")) return do_cksum(w);
	if (!strcmp(c, "tree_sum")) return do_tree_sum(w);
	if (!strcmp(c, "mount")) return do_mount(w);
	if (!strcmp(c, "mkdir")) return do_mkdir(w);
	if (!strcmp(c, "mknod")) return do_mknod(w);
	if (!strcmp(c, "cp")) return do_cp(w);
	if (!strcmp(c, "stty")) return do_stty(w);
	if (!strcmp(c, "ifconfig")) return do_ifconfig(w);
	if (!strcmp(c, "route")) return do_route(w);
	if (!strcmp(c, "put") && n > 2) return do_put(w, line);
	if (!strcmp(c, "umount") && n == 2) return umount(w[1]) < 0 ? fail(w, NULL) : 0;
	if (!strcmp(c, "chmod") && n > 2) {
		for (int i = 2; i < n; i++)
			if (chmod(w[i], strtol(w[1], NULL, 8)) < 0) bad |= fail(w, w[i]);
		return bad;
	}
	if (!strcmp(c, "touch") && n > 1) {
		for (int i = 1; i < n; i++) {
			int fd = open(w[i], O_WRONLY | O_CREAT | O_NOCTTY | O_NONBLOCK, 0666);
			if (fd < 0) { bad |= fail(w, w[i]); continue; }
			futimens(fd, NULL);
			close(fd);
		}
		return bad;
	}
	if (!strcmp(c, "rm") && n > 1 && !strcmp(w[1], "-f")) {
		for (int i = 2; i < n; i++)
			if (unlink(w[i]) < 0 && errno != ENOENT) bad |= fail(w, w[i]);
		return bad;
	}
	if (!strcmp(c, "date") && n == 3 && !strcmp(w[1], "-s") && w[2][0] == '@') {
		struct timespec t = { .tv_sec = atoll(w[2] + 1) };
		return clock_settime(CLOCK_REALTIME, &t) < 0 ? fail(w, NULL) : 0;
	}
	errno = 0;
	return fail(w, NULL);
}

static int lines(const char *text)
{
	static char buf[4096], whole[4096];
	int failed = 0;
	while (*text) {
		size_t n = strcspn(text, "\n");
		char *w[MAXWORDS + 1];
		int k = 0;
		if (n < sizeof buf) {
			memcpy(buf, text, n);
			buf[n] = 0;
			memcpy(whole, buf, n + 1);
			for (char *s = strtok(buf, " \t"); s && k < MAXWORDS; s = strtok(NULL, " \t")) w[k++] = s;
			w[k] = NULL;
			/* (the text of `put FILE TEXT`, possibly behind `quiet`: from the original line, where the third word starts) */
			const char *rest = "";
			for (int i = 0; i + 1 < k; i++)
				if (!strcmp(w[i], "put") && i + 2 < k) { rest = whole + (w[i + 2] - buf); break; }
			if (k && w[0][0] != '#') failed += run(w, k, rest);
		} else {
			fprintf(stderr, "rv-do: a line of %d characters is too long\n", (int)n);
			failed++;
		}
		text += n;
		if (*text) text++;
	}
	return failed > 100 ? 100 : failed;
}

static int enter(int argc, char **argv)
{
	int i = 1;
	while (i < argc && strcmp(argv[i], "--")) i++;
	if (i + 1 >= argc) { fprintf(stderr, "usage: rv-do enter ROOT [NAME=VALUE...] -- PROGRAM [ARGUMENT...]\n"); return 125; }
	if (chroot(argv[0]) < 0 || chdir("/") < 0) { perror(argv[0]); return 126; }
	argv[i] = NULL;
	execve(argv[i + 1], argv + i + 1, argv + 1);
	perror(argv[i + 1]);
	return 127;
}

/* Is it there: a path, or one of several with a colon between them. */
static int there(const char *p)
{
	struct stat st;
	char one[4096];
	for (;;) {
		size_t n = strcspn(p, ":");
		if (n < sizeof one) {
			memcpy(one, p, n);
			one[n] = 0;
			if (stat(one, &st) == 0) return 1;
		}
		if (!p[n]) return 0;
		p += n + 1;
	}
}

static int wait_for(int argc, char **argv)
{
	long tries = atol(argv[0]) * 200;
	pid_t pid = atol(argv[1]);
	struct timespec t = { 0, 5000000 };
	int i = 2;
	for (;;) {
		while (i < argc && there(argv[i])) i++;
		if (i == argc) return 0;
		if (pid > 0 && kill(pid, 0) < 0 && errno == ESRCH) return 2;
		if (tries-- <= 0) return 1;
		nanosleep(&t, NULL);
	}
}

int main(int argc, char **argv)
{
	if (argc == 2) return lines(argv[1]);
	if (argc > 4 && !strcmp(argv[1], "enter")) return enter(argc - 2, argv + 2);
	if (argc > 4 && !strcmp(argv[1], "wait")) return wait_for(argc - 2, argv + 2);
	fprintf(stderr, "usage: rv-do LINES | rv-do enter ROOT [NAME=VALUE...] -- PROGRAM [ARGUMENT...] | rv-do wait SECONDS PID PATH...\n");
	return 2;
}

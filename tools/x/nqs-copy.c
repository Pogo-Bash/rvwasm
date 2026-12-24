/* nqs-copy NQS BUILD FINAL [SOURCE DIR]...: what nqs-run's per-boot loop does, in ONE process.
 *
 * nqs-run (on the nqs disk) copies the files of NQS/share/nqs/maps.list (lines "SIZE PATH", PATH relative to NQS/usr) into
 * /run/nqs the first time a native program starts: per file `rm`, `mkdir`, `dd` (seek: ftruncate gives the file its size, which
 * on this kernel's in-memory file system allocates one contiguous run, what Qt's MAP_SHARED needs) and `dd` (the content, notrunc).
 * That is 4 process creations per file, 598 in all, 46 s. This does the same with open/ftruncate/write in a single process.
 * Before that it copies the trees nqs-run copies with `cp -a`: each SOURCE (a directory) into BUILD/DIR, under its own name; a SOURCE that is
 * not there is left out, and so are files called mime.cache (nqs-run removes that one from its copy).
 *
 * /init runs it in the background after the Debian mounts: BUILD (a directory in /debian/run) gets the files, then BUILD/ready, then
 * BUILD is renamed to FINAL (rename(2) is atomic and fails if nqs-run has made FINAL meanwhile, in which case nqs-run's own copy stands
 * and this one is removed: a launch during the copy never sees a half copy). Exit 0 only when FINAL is in place; else BUILD is gone. */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static void mkdirs(char *p)
{
	for (char *s = p + 1; *s; s++) {
		if (*s == '/') {
			*s = 0;
			mkdir(p, 0777);
			*s = '/';
		}
	}
}

/* One file: its size first, then the content. */
static int copy_file(const char *src, const char *dst, long long size, mode_t mode)
{
	static char buf[65536];
	int in = open(src, O_RDONLY);
	if (in < 0) {
		perror(src);
		return -1;
	}
	int out = open(dst, O_WRONLY | O_CREAT, mode);
	if (out < 0 || ftruncate(out, size) < 0) {
		perror(dst);
		close(in);
		if (out >= 0) close(out);
		return -1;
	}
	ssize_t r, w = 0;
	while ((r = read(in, buf, sizeof buf)) > 0) {
		for (ssize_t o = 0; o < r; o += w) {
			w = write(out, buf + o, r - o);
			if (w < 0) break;
		}
		if (w < 0) break;
	}
	if (r < 0 || w < 0) perror(dst);
	close(in);
	return close(out) < 0 || r < 0 || w < 0 ? -1 : 0;
}

/* A tree, as `cp -a` does it: modes, times and symbolic links kept (everything here is root's). */
static int copy_tree(const char *src, const char *dst)
{
	struct stat st;
	struct dirent *e;
	int bad = 0;
	DIR *d = opendir(src);
	if (!d || fstat(dirfd(d), &st) < 0 || (mkdir(dst, 0700) < 0 && errno != EEXIST)) {
		perror(d ? dst : src);
		if (d) closedir(d);
		return -1;
	}
	struct timespec dir_times[2] = { st.st_atim, st.st_mtim };
	mode_t dir_mode = st.st_mode & 07777;
	while (!bad && (e = readdir(d))) {
		if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..") || !strcmp(e->d_name, "mime.cache")) continue;
		size_t a = strlen(src) + strlen(e->d_name) + 2, b = strlen(dst) + strlen(e->d_name) + 2;
		char *from = malloc(a), *to = malloc(b);  /* (not on the stack: it is small here, and this recurses) */
		snprintf(from, a, "%s/%s", src, e->d_name);
		snprintf(to, b, "%s/%s", dst, e->d_name);
		if (lstat(from, &st) < 0) {
			perror(from);
			bad = -1;
		} else if (S_ISDIR(st.st_mode)) {
			bad = copy_tree(from, to);
		} else if (S_ISLNK(st.st_mode)) {
			char target[1024];
			ssize_t n = readlink(from, target, sizeof target - 1);
			target[n < 0 ? 0 : n] = 0;
			if (n < 0 || symlink(target, to) < 0) {
				perror(to);
				bad = -1;
			}
		} else {
			struct timespec times[2] = { st.st_atim, st.st_mtim };
			bad = copy_file(from, to, st.st_size, st.st_mode & 0777);
			if (!bad) utimensat(AT_FDCWD, to, times, 0);
		}
		free(from);
		free(to);
	}
	closedir(d);
	chmod(dst, dir_mode);
	utimensat(AT_FDCWD, dst, dir_times, 0);
	return bad;
}

static void remove_tree(const char *path)
{
	struct dirent *e;
	DIR *d = opendir(path);
	while (d && (e = readdir(d))) {
		if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
		size_t n = strlen(path) + strlen(e->d_name) + 2;
		char *p = malloc(n);
		struct stat st;
		snprintf(p, n, "%s/%s", path, e->d_name);
		if (lstat(p, &st) == 0 && S_ISDIR(st.st_mode)) remove_tree(p);
		else unlink(p);
		free(p);
	}
	if (d) closedir(d);
	rmdir(path);
}

static int copy_all(int argc, char **argv);

int main(int argc, char **argv)
{
	if (argc < 4 || argc % 2) {
		fprintf(stderr, "usage: nqs-copy NQS BUILD FINAL [SOURCE DIR]...\n");
		return 2;
	}
	if (argc > 4) remove_tree(argv[2]);  /* (without SOURCEs the caller has put the trees there: an /init from before this did) */
	int bad = copy_all(argc, argv);
	if (bad) remove_tree(argv[2]);
	return bad;
}

static int copy_all(int argc, char **argv)
{
	const char *nqs = argv[1], *build = argv[2], *final = argv[3];
	char path[4096], src[4096], line[4096];
	struct timespec t0, t1;
	clock_gettime(CLOCK_MONOTONIC, &t0);
	for (int i = 4; i + 1 < argc; i += 2) {
		const char *name = strrchr(argv[i], '/');
		if (access(argv[i], F_OK) < 0) continue;
		snprintf(path, sizeof path, "%s/%s/%s", build, argv[i + 1], name ? name + 1 : argv[i]);
		mkdirs(path);
		if (copy_tree(argv[i], path) < 0) return 1;
	}
	snprintf(path, sizeof path, "%s/share/nqs/maps.list", nqs);
	FILE *l = fopen(path, "r");
	if (!l) {
		perror(path);
		return 1;
	}
	long n = 0;
	while (fgets(line, sizeof line, l)) {
		char *sp = strchr(line, ' ');
		if (!sp) continue;
		*sp = 0;
		char *f = sp + 1;
		f[strcspn(f, "\r\n")] = 0;
		long long size = atoll(line);
		if (!*f) continue;
		snprintf(path, sizeof path, "%s/%s", build, f);
		snprintf(src, sizeof src, "%s/usr/%s", nqs, f);
		unlink(path);
		mkdirs(path);
		if (copy_file(src, path, size, 0666) < 0) return 1;
		n++;
	}
	fclose(l);
	snprintf(path, sizeof path, "%s/ready", build);
	int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0666);
	if (fd < 0 || write(fd, "ready\n", 6) != 6) {
		perror(path);
		return 1;
	}
	close(fd);
	if (rename(build, final) < 0) {
		fprintf(stderr, "nqs-copy: %s -> %s: %s (%ld files copied)\n", build, final, strerror(errno), n);
		return 1;
	}
	clock_gettime(CLOCK_MONOTONIC, &t1);
	fprintf(stderr, "nqs-copy: %ld files in %ld ms, %s ready\n", n, (long)((t1.tv_sec - t0.tv_sec) * 1000 + (t1.tv_nsec - t0.tv_nsec) / 1000000), final);
	return 0;
}

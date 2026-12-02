/* sysloop MODE N: N times around a loop that makes one system call (or none), timed with the monotonic clock.
 * Prints: sysloop MODE N NANOSECONDS NS_PER_ITERATION. For measuring what a system call costs a program run by rv
 * (a region exit, the interpreter's ecall, the call itself, a region entry) against the same program native. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/syscall.h>

static volatile unsigned long sink;

static unsigned long long now(void)
{
	struct timespec ts;

	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (unsigned long long)ts.tv_sec * 1000000000ull + (unsigned long long)ts.tv_nsec;
}

int main(int argc, char **argv)
{
	const char *mode = argc > 1 ? argv[1] : "getppid";
	long n = argc > 2 ? atol(argv[2]) : 100000;
	char buf[64];
	int zero = open("/dev/zero", O_RDONLY), null = open("/dev/null", O_WRONLY);
	unsigned long acc = 1;
	unsigned long long t0, t1;

	memset(buf, 1, sizeof(buf));
	t0 = now();
	if (!strcmp(mode, "none")) {
		for (long i = 0; i < n; i++) {
			acc = acc * 6364136223846793005ul + 1442695040888963407ul;
			buf[acc >> 58] ^= (char)acc;
		}
	} else if (!strcmp(mode, "getppid")) {
		for (long i = 0; i < n; i++) {
			acc = acc * 6364136223846793005ul + 1442695040888963407ul;
			buf[acc >> 58] ^= (char)acc;
			acc += (unsigned long)syscall(SYS_getppid);
		}
	} else if (!strcmp(mode, "read")) {
		for (long i = 0; i < n; i++) {
			acc = acc * 6364136223846793005ul + 1442695040888963407ul;
			buf[acc >> 58] ^= (char)acc;
			acc += (unsigned long)read(zero, buf, 8);
		}
	} else if (!strcmp(mode, "write")) {
		for (long i = 0; i < n; i++) {
			acc = acc * 6364136223846793005ul + 1442695040888963407ul;
			buf[acc >> 58] ^= (char)acc;
			acc += (unsigned long)write(null, buf, 8);
		}
	} else {
		fprintf(stderr, "usage: sysloop none|getppid|read|write N\n");
		return 2;
	}
	t1 = now();
	sink = acc;
	/* (no floating point here: the native Linux/Wasm build's long double support does not link cleanly) */
	printf("sysloop %s %ld %llu %llu.%llu\n", mode, n, t1 - t0, (t1 - t0) / (unsigned long long)n,
	       (t1 - t0) * 10 / (unsigned long long)n % 10);
	return 0;
}

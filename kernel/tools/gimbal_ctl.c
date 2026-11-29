// SPDX-License-Identifier: GPL-2.0-only
/*
 * gimbal-ctl: zero-dependency native CLI for Stage 1 verification of /dev/gimbal.
 */

#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include "../gimbal_pwm/uapi/gimbal.h"

static void usage(const char *prog)
{
	fprintf(stderr,
		"Usage:\n"
		"  %s [--device PATH] [--dry-run] set <pan_mdeg> <tilt_mdeg>\n"
		"  %s [--device PATH] get\n"
		"  %s [--device PATH] center\n"
		"  %s [--device PATH] sweep\n"
		"\n"
		"Limits (mdeg): pan [%d, %d], tilt [%d, %d]\n",
		prog, prog, prog, prog,
		GIMBAL_PAN_MIN_MDEG, GIMBAL_PAN_MAX_MDEG,
		GIMBAL_TILT_MIN_MDEG, GIMBAL_TILT_MAX_MDEG);
}

static bool parse_i32(const char *s, int32_t *out)
{
	char *end = NULL;
	long val;

	errno = 0;
	val = strtol(s, &end, 10);
	if (errno != 0 || end == s || *end != '\0')
		return false;
	if (val < INT32_MIN || val > INT32_MAX)
		return false;
	*out = (int32_t)val;
	return true;
}

static uint32_t mdeg_to_duty_ns(int32_t mdeg)
{
	int64_t span = (int64_t)GIMBAL_PWM_MAX_DUTY_NS - GIMBAL_PWM_MIN_DUTY_NS;
	int64_t shifted = (int64_t)mdeg + GIMBAL_SERVO_HALF_SPAN_MDEG;
	int64_t duty = (int64_t)GIMBAL_PWM_MIN_DUTY_NS +
		       (shifted * span) / (2 * GIMBAL_SERVO_HALF_SPAN_MDEG);

	if (duty < GIMBAL_PWM_MIN_DUTY_NS)
		duty = GIMBAL_PWM_MIN_DUTY_NS;
	if (duty > GIMBAL_PWM_MAX_DUTY_NS)
		duty = GIMBAL_PWM_MAX_DUTY_NS;
	return (uint32_t)duty;
}

static int validate_limits(const struct gimbal_angle *ang)
{
	if (ang->pan_mdeg < GIMBAL_PAN_MIN_MDEG ||
	    ang->pan_mdeg > GIMBAL_PAN_MAX_MDEG ||
	    ang->tilt_mdeg < GIMBAL_TILT_MIN_MDEG ||
	    ang->tilt_mdeg > GIMBAL_TILT_MAX_MDEG)
		return -EINVAL;
	return 0;
}

static int do_set(int fd, const struct gimbal_angle *ang)
{
	if (ioctl(fd, GIMBAL_IOC_SET_ANGLE, ang) < 0) {
		fprintf(stderr, "GIMBAL_IOC_SET_ANGLE(%d, %d) failed: %s\n",
			ang->pan_mdeg, ang->tilt_mdeg, strerror(errno));
		return 1;
	}
	printf("set pan=%d mdeg tilt=%d mdeg\n", ang->pan_mdeg, ang->tilt_mdeg);
	return 0;
}

int main(int argc, char **argv)
{
	const char *dev_path = "/dev/gimbal";
	bool dry_run = false;
	int argi = 1;

	while (argi < argc) {
		if (strcmp(argv[argi], "--device") == 0 && argi + 1 < argc) {
			dev_path = argv[argi + 1];
			argi += 2;
		} else if (strcmp(argv[argi], "--dry-run") == 0) {
			dry_run = true;
			argi += 1;
		} else if (strcmp(argv[argi], "-h") == 0 ||
			   strcmp(argv[argi], "--help") == 0) {
			usage(argv[0]);
			return 0;
		} else {
			break;
		}
	}

	if (argi >= argc) {
		usage(argv[0]);
		return 2;
	}

	const char *cmd = argv[argi];

	if (strcmp(cmd, "set") == 0) {
		struct gimbal_angle ang;

		if (argi + 2 >= argc ||
		    !parse_i32(argv[argi + 1], &ang.pan_mdeg) ||
		    !parse_i32(argv[argi + 2], &ang.tilt_mdeg)) {
			usage(argv[0]);
			return 2;
		}
		if (dry_run) {
			if (validate_limits(&ang) != 0) {
				fprintf(stderr, "dry-run rejected out-of-range angle: pan=%d tilt=%d\n",
					ang.pan_mdeg, ang.tilt_mdeg);
				return 1;
			}
			printf("dry-run ok: pan=%d mdeg (%u ns), tilt=%d mdeg (%u ns)\n",
			       ang.pan_mdeg, mdeg_to_duty_ns(ang.pan_mdeg),
			       ang.tilt_mdeg, mdeg_to_duty_ns(ang.tilt_mdeg));
			return 0;
		}
		int fd = open(dev_path, O_RDWR);
		if (fd < 0) {
			fprintf(stderr, "open(%s) failed: %s\n", dev_path, strerror(errno));
			return 1;
		}
		int rc = do_set(fd, &ang);
		close(fd);
		return rc;
	}

	int fd = open(dev_path, O_RDWR);
	if (fd < 0) {
		fprintf(stderr, "open(%s) failed: %s\n", dev_path, strerror(errno));
		return 1;
	}

	int rc = 0;
	if (strcmp(cmd, "get") == 0) {
		struct gimbal_angle ang = {0, 0};
		if (ioctl(fd, GIMBAL_IOC_GET_ANGLE, &ang) < 0) {
			fprintf(stderr, "GIMBAL_IOC_GET_ANGLE failed: %s\n", strerror(errno));
			rc = 1;
		} else {
			printf("%d %d\n", ang.pan_mdeg, ang.tilt_mdeg);
		}
	} else if (strcmp(cmd, "center") == 0) {
		if (ioctl(fd, GIMBAL_IOC_CENTER) < 0) {
			fprintf(stderr, "GIMBAL_IOC_CENTER failed: %s\n", strerror(errno));
			rc = 1;
		} else {
			printf("centered (0, 0)\n");
		}
	} else if (strcmp(cmd, "sweep") == 0) {
		static const struct gimbal_angle steps[] = {
			{ 0, 0 }, { -30000, 0 }, { 30000, 0 }, { 0, 0 },
			{ 0, -15000 }, { 0, 20000 }, { 0, 0 },
		};
		size_t i;
		for (i = 0; i < sizeof(steps) / sizeof(steps[0]); i++) {
			rc = do_set(fd, &steps[i]);
			if (rc != 0)
				break;
			usleep(500000);
		}
	} else {
		usage(argv[0]);
		rc = 2;
	}

	close(fd);
	return rc;
}

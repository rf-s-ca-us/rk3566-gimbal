CC ?= gcc
CFLAGS ?= -O2 -Wall -Wextra -Werror -std=c11 -D_DEFAULT_SOURCE
LDFLAGS ?=

all: gimbal-ctl

gimbal-ctl: gimbal_ctl.c ../gimbal_pwm/uapi/gimbal.h
	$(CC) $(CFLAGS) -o $@ gimbal_ctl.c $(LDFLAGS)

clean:
	rm -f gimbal-ctl

.PHONY: all clean

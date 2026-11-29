obj-m := gimbal_pwm.o

KSRC ?= /lib/modules/$(shell uname -r)/build
SRC := $(shell pwd)

all:
	$(MAKE) -C $(KSRC) M=$(SRC) modules

modules_install:
	$(MAKE) -C $(KSRC) M=$(SRC) modules_install

clean:
	$(MAKE) -C $(KSRC) M=$(SRC) clean

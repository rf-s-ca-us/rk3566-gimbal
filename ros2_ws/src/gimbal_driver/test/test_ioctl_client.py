from gimbal_driver.ioctl_client import (
    ANGLE_STRUCT,
    GIMBAL_IOC_CENTER,
    GIMBAL_IOC_GET_ANGLE,
    GIMBAL_IOC_SET_ANGLE,
    GimbalIoctlClient,
    deg_to_mdeg,
)


def test_ioctl_numbers_match_linux_uapi():
    assert GIMBAL_IOC_SET_ANGLE == 0x40084701
    assert GIMBAL_IOC_GET_ANGLE == 0x80084702
    assert GIMBAL_IOC_CENTER == 0x00004703


def test_deg_to_mdeg_clamps_to_mechanical_limits():
    assert deg_to_mdeg(45.0, 20.0) == (45000, 20000)
    assert deg_to_mdeg(120.0, -80.0) == (75000, -30000)
    assert deg_to_mdeg(-90.0, 60.0) == (-75000, 45000)


def test_ioctl_client_set_get_center():
    calls = []

    def fake_ioctl(fd, req, buf=None, mutate=False):
        calls.append((fd, req, bytes(buf) if buf is not None else None))
        if req == GIMBAL_IOC_GET_ANGLE and buf is not None:
            buf[:] = ANGLE_STRUCT.pack(12500, -5000)
        return 0

    client = GimbalIoctlClient(ioctl_fn=fake_ioctl, fd=42)
    assert client.set_angle_deg(30.0, -10.0) == (30000, -10000)
    assert client.get_angle_deg() == (12.5, -5.0)
    client.center()

    assert calls[0] == (42, GIMBAL_IOC_SET_ANGLE, ANGLE_STRUCT.pack(30000, -10000))
    assert calls[1][1] == GIMBAL_IOC_GET_ANGLE
    assert calls[2] == (42, GIMBAL_IOC_CENTER, None)

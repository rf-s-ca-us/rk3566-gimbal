# rk3566-gimbal — RK3566 二轴视觉追踪云台

基于野火 LubanCat1-BTB（Yocto scarthgap 5.0.20 · Linux 6.1.57 · Podman 5.0.3），按四阶段递进实现「板载硬件 PWM 驱动 → ROS 2 视觉追踪闭环 → 开源 RKNN NPU 加速 → 自训手势小模型」。

## 架构边界

- **宿主机（Yocto 6.1.57 原生）**：仅承载硬件 PWM 设备树节点、`gimbal_pwm.ko`（`/dev/gimbal`，内核态硬限位）与阶段 1 静态 C 测试工具 `gimbal-ctl`，零侵入常驻 Hermes 飞书网关。
- **Podman 容器（阶段 2~4）**：运行 `arm64` ROS 2 Humble + OpenCV + `librknnrt 2.x`，透传 `/dev/gimbal`、`/dev/video0`、`/dev/dri`。
- **双仓分工（方案 1）**：`yocto-rk3566/meta-lubancat/` 作为内核驱动单一真源（DTS `J35` 引脚绑定 + `recipes-kernel/gimbal-pwm/`，公开 CI 免配 PAT 直接编译）；本私有仓保存共享 UAPI 头文件、原生 `gimbal-ctl`、容器定义、ROS 2 功能包与 ML 脚本。

## 目录布局

```text
rk3566-gimbal/
├── kernel/
│   ├── uapi/gimbal.h         # 与 meta-lubancat/recipes-kernel/gimbal-pwm 同步的 UAPI 契约
│   └── tools/                # 阶段 1 无依赖原生 C CLI (gimbal-ctl)
├── container/                # arm64 ROS 2 Humble + RKNN Containerfile 与 podman 启动脚本
├── ros2_ws/src/
│   ├── gimbal_interfaces/    # Target.msg / GimbalAngle.msg
│   ├── gimbal_driver/        # /dev/gimbal ioctl 封装 + /gimbal/center 服务
│   ├── gimbal_tracker/       # 死区 + PD 控制器 + 手势防抖状态机
│   ├── gimbal_detectors/     # 色块检测 / RKNN YOLO / 手势检测（统一输出 /gimbal/target）
│   └── gimbal_bringup/       # launch 文件与参数 yaml
├── ml/
│   ├── rknn_convert/         # 阶段 3/4 PC 端 ONNX → RK3566 INT8 .rknn 转换
│   └── train_gesture/        # 阶段 4 RTX 4060 手势小模型训练
└── scripts/
    └── board-acceptance.sh   # 实机验收脚本
```

## 硬件供电安全红线

双舵机（MG90S / MG996R）必须由**独立 5V 3A 电源**供电并与 LubanCat **GND 共地**；严禁从 40-pin 排针的 5V 引脚直接给舵机供电，避免堵转电流拉垮主板导致掉电重启。

## 快速自检（开发机）

```bash
# 1. 编译阶段 1 原生测试工具
make -C kernel/tools

# 2. 运行阶段 2 控制逻辑与协议 host 单元测试
pytest -q ros2_ws/src/gimbal_tracker/test ros2_ws/src/gimbal_driver/test
```

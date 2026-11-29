# 阶段 3 / 4 · PC 端 ONNX → RK3566 INT8 RKNN 转换

本目录在开发机（x86_64 + `rknn-toolkit2 2.3.2`）运行，将开源 YOLOv8n（阶段 3）或自训手势模型（阶段 4）导出并量化为 `target=rk3566` 的 INT8 `.rknn` 模型。

## 版本对齐约束

- `rknn-toolkit2` 版本与容器内 `librknnrt.so` / `rknn-toolkit-lite2` 大版本必须保持 2.x 一致。
- 推荐输入尺寸 `320x320`（RK3566 NPU 实机目标 ≥ 15 FPS，单帧 ≤ 60ms）。
- 数据集图片、中间 `.onnx` 与生成 `.rknn` 不入 Git（已由 `.gitignore` 忽略）。

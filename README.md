# System Monitor

Linux 系统资源监控工具，支持 CPU / GPU / 内存 / 磁盘 / 网络的实时监控与图表展示。

![screenshot](screenshot.png)

## 功能

- **CPU**：频率、占用率、核心数
- **GPU（AMD）**：SCLK 频率、MCLK 频率、占用率、功耗、显存
- **内存**：占用率、总容量
- **磁盘**：占用率、实时读写速度
- **网络**：实时上下行速度
- **图表**：CPU / GPU 双曲线滚动图表（60 秒历史）

## 环境要求

- Python 3.8+
- Linux（AMD GPU，需要 sysfs 接口）
- 仅依赖 `psutil`

## 安装

```bash
pip install -r requirements.txt
```

## 运行

```bash
python3 monitor.py
```

## AMD GPU 支持说明

GPU 数据通过 sysfs 直接读取，无需额外驱动。已在以下环境验证：

- AMD RX 580（Polaris 10）
- 内核 sysfs 路径：`/sys/class/drm/card0/device/hwmon/hwmon2/`

# 在 ARM64 UEFI 中验证 GOP 诊断程序

这里测试 [probe/main.zig](../probe/main.zig) 编译出的 **EFI 应用**。QEMU 运行通用 ArmVirt 固件，不模拟 MT8775、Mali-G615 或 OPPO 面板。本测试无需平板、Android 镜像、USB 或解锁。

## 复现

从仓库根目录开始。按[主说明](../README.md#快速复现)准备 Python 和 Zig 0.13.0。以下使用 Ubuntu 22.04 的发行版包：

~~~sh
sudo apt-get install --no-install-recommends qemu-system-arm qemu-efi-aarch64 seabios
python3 -B check.py
python3 -B -m vm.run
~~~

也可以先在 Windows 执行 `python -B check.py`，再从同一目录执行
`wsl.exe -d Ubuntu-22.04 --exec python3 -B -m vm.run`。
若已用 dpkg-deb 将 Ubuntu amd64 软件包和依赖解压到私有目录而未做系统安装，在最后一条命令末尾加 `--prefix .tools/qemu`。该目录下应有 usr/bin/qemu-system-aarch64、usr/lib/x86_64-linux-gnu 和 usr/share/qemu-efi-aarch64/QEMU_EFI.fd 等。可用 `--firmware` 指定 ArmVirt 固件，`--timeout 90` 调整每个虚拟机的等待秒数。

## 测试方法

1. [check.py](../check.py) 构建目标应用和仅用于虚拟机的 [父应用](harness.zig)。两者都必须是 ARM64 EFI 应用，且父应用中能逐字节找到本次编译的子应用。
2. [运行器](run.py) 为每种情况新建独立的临时 FAT 目录，只放入 EFI/BOOT/BOOTAA64.EFI（父应用）。QEMU 使用 virt、Cortex-A57、TCG、512 MiB RAM、只读磁盘、串口和无网络配置。不映射物理磁盘或 USB。
3. 父应用请 EDK II 从内存加载子应用，并在子应用返回后输出真实的 StartImage 状态。宿主检查返回码、输出顺序与布局等式，再通过 QMP 退出 QEMU。早退、超时、重复结果、状态或范围不符均报错。单独看到 UEFI Shell 不算通过。

| 用例 | 虚拟硬件 | 期望的 StartImage 返回值 | 额外断言 |
| --- | --- | --- | --- |
| ramfb | ramfb | 0，EFI_SUCCESS | 行字节 = 跨度 × 4；所需容量不超过缓冲大小；地址不回绕 |
| blt | virtio-gpu-pci | 0x8000000000000003，EFI_UNSUPPORTED | 仅 BLT，格式 3，无直接线性缓冲，不能按普通显存处理 |
| none | 不添加显示设备 | 0x800000000000000e，EFI_NOT_FOUND | 子应用明确报告未找到 GOP |

后两项是**负向测试**。这里断言的是当前 QEMU/固件组合的行为，其他版本若暴露了不同的图形接口，必须重新检查，不会自动改成通过。虚拟帧缓冲地址、分辨率都不是板级配置。

## 证据

[已验证的结果和串口摘录](verified.json) 对应 [5d213fa](https://github.com/mengshuimeng/UniXNU-OPD2613/commit/5d213faeabfc2bafd695168e12d305d6f67c1243)。QEMU 6.2.0 的 ramfb 模式实测 800×600、每行 3200 字节，所需 1,920,000 字节小于分配的 3,145,728 字节。三次启动的子程序完全相同。

三个用例全部通过才生成 `build/vm/report.json`，其中包括应用与固件的 SHA256、QEMU 版本、三组串口关键行。原始串口和模拟器诊断仅保存在本地 `build/vm/*.log`；测试程序、虚拟盘、工具、固件不纳入版本库。不同构建的 PE 时间戳可能不同，应核对同一次运行的哈希。

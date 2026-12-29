# 在 ARM64 UEFI 中验证设备树、内存表和显示诊断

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
2. [运行器](run.py) 为每种情况新建独立的临时 FAT 目录，只放入 EFI/BOOT/BOOTAA64.EFI（父应用）。QEMU 使用 virt、Cortex-A57、TCG、只读磁盘、串口和无网络配置。不映射物理磁盘或 USB。
3. 父应用请 EDK II 从内存加载子应用，并在子应用返回后输出真实的 StartImage 状态。宿主检查返回码、输出顺序与布局等式，再通过 QMP 退出 QEMU。早退、超时、重复结果、状态或范围不符均报错。单独看到 UEFI Shell 不算通过。

| 用例 | 虚拟硬件 | 期望的 StartImage 返回值 | 额外断言 |
| --- | --- | --- | --- |
| ramfb | ramfb | 0，EFI_SUCCESS | 行字节 = 跨度 × 4；所需容量不超过缓冲大小；地址不回绕 |
| blt | virtio-gpu-pci | 0x8000000000000003，EFI_UNSUPPORTED | 仅 BLT，格式 3，无直接线性缓冲，不能按普通显存处理 |
| none | 不添加显示设备 | 0x800000000000000e，EFI_NOT_FOUND | 子应用明确报告未找到 GOP |
| dt-v2 | ramfb，2 核，512 MiB，GICv2 | 0 | 设备树包含 2 个启用的 CPU、536870912 字节 RAM、PSCI HVC、GICv2 |
| dt-v3 | ramfb，4 核，512 MiB，GICv3 | 0 | CPU 和 GIC 改变，RAM 不变 |
| dt-large | ramfb，4 核，768 MiB，GICv3 | 0 | RAM 增至 805306368 字节，EFI 常规内存页数也应增加 |

前三项使用 1 核、512 MiB 和 ACPI，固件没有发布设备树。blt 和 none 是**负向测试**，要求失败码、内存统计和无可用帧缓冲的报告同时符合预期。后三项关闭 ACPI，使用 ArmVirt 实际提供的 DTB；不得误报为 MT6878 或已知 UFS 主控。这里断言的是当前 QEMU/固件组合的行为，其他版本若暴露不同接口，须重新检查。

## 读取范围和判定

- [设备树](../probe/fdt.zig)：按 [UEFI 配置表](https://uefi.org/specs/UEFI/2.10/04_EFI_System_Table.html#devicetree-tables) 查找 DTB。只在一个符合条件的数据描述符内解析 [FDT v17](https://devicetree-specification.readthedocs.io/en/stable/flattened-format.html)，上限 4 MiB、32 层。缺失与解析失败分开报告；失败时仍收集 GOP 和内存表，最后返回 DeviceError。
- `ram_bytes` 只累计根节点下启用的 memory 节点的 reg 长度，未去重、未扣除保留区；0 也可能表示缺少信息。CPU 数量指设备树描述的启用核心数，不代表次核实际启动。UFS 按直接父总线的单元宽度解码，只有根总线或所有中间总线都显式给出空 ranges 时才核对基址；不访问控制器。地址匹配由合成用例测试，不是实机验证。
- [内存表](../probe/memory.zig)：通过 [GetMemoryMap](https://uefi.org/specs/UEFI/2.10/07_Services_Boot_Services.html) 取得临时快照，按固件返回的描述符步长处理，拒绝重叠或回绕的区间。计数单位是 4 KiB 的 UEFI 常规内存页，不等于总 RAM。比较 dt-v3 和 dt-large 时，除 RAM 外配置相同；页数差应为 65536，允许固件分配波动 ±1024 页。
- ramfb 的整个缓冲区应被非常规内存描述符覆盖。`nonconventional` **不能证明**显示控制器拥有该区间、区间可写或已被保留。程序不读写像素、不访问 MMIO 寄存器、不退出 Boot Services。不得将虚拟机地址写入 Air6 配置。

## 证据

[六组平台诊断记录](platform-verified.json) 对应 [4da2cfd](https://github.com/mengshuimeng/UniXNU-OPD2613/commit/4da2cfd7749d382ae47fd0982e65d1b8bea8e39c)。两轮构建和运行的关键串口输出相同，记录中保留第二轮的哈希。4 核 GICv3 组增加 256 MiB 内存后，设备树所报容量从 536870912 变为 805306368 字节，UEFI 常规内存从 120199 增至 185735 页，差值恰好为 65536 页。三种 ACPI 配置仍返回原来的三种状态。

[历史 GOP 测试](verified.json) 对应 [5d213fa](https://github.com/mengshuimeng/UniXNU-OPD2613/commit/5d213faeabfc2bafd695168e12d305d6f67c1243)，仅覆盖最初三种显示路径。

六个用例及跨配置检查全部通过才生成 `build/vm/report.json`，其中包括应用与固件的 SHA256、QEMU 版本、各组配置和串口关键行。原始串口和模拟器诊断仅保存在本地 `build/vm/*.log`；测试程序二进制、虚拟盘、工具、固件不纳入版本库。不同构建的 PE 时间戳可能不同，应核对同一次运行的哈希。

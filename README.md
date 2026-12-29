# UniXNU · OPPO Pad Air6 (OPD2613)

面向 **OP6930L1 / MT8775 / Mali-G615 MC2** 的独立移植实验。目标是先验证启动所需的板级条件，再验证图形路径。当前可以在电脑上复现，不需要平板或解锁。

**没有可刷写镜像。** 本仓库的 EFI 应用依赖已经运行的 UEFI 环境，不能初始化这台平板，也不是 Android 启动镜像。未完成 OPD2613 的固件、XNU 启动、iPadOS 或 Metal 加速。

## 可复现的成果

[ARM64 虚拟机验证记录](vm/platform-verified.json) · 24 项 Python 测试、18 项 Zig 测试、6 种 QEMU 引导配置通过。复跑时六组关键串口输出与首轮一致。只验证诊断程序，不代表整机移植完成。

[NativeMali 主机验证记录](gpu/valhall-verified.md) · 两个合成片元着色器各生成 128 字节 Valhall 机器码；内置回归子集成功编译 8 次，未使用平板。

[CSF v11 主机验证记录](gpu/csf-verified.md) · 计算和绘制命令均已编码、解码并重放核对。上游 12 组通过，2 组缺外部 AIR 样本。

| 模块 | 已验证 | 不能由此推出 |
| --- | --- | --- |
| [板级对照](board/README.md) | 9 项中平台族和 UFS 主控基址相同，显示尺寸不同，6 项未知 | 参考手机的 PHY、帧缓冲和 GIC 参数可以直接使用 |
| [MT6878 设备树对照](board/mt6878-reference.md) | 核对 Air5、Pad Go 2 和 CMF 参考源码，记录 CPU 编号、定时器、UFS 总线与显示保留区的差异 | Air6 的中断、内存和显示参数已经确定 |
| [ARM64 UEFI 虚拟机](vm/README.md) | 区分线性帧缓冲、仅 BLT、无 GOP；读取设备树中的 CPU、RAM、PSCI 和 GIC，并用 UEFI 内存表复核 RAM 增量 | 目标板已有 UEFI 或屏幕可用 |
| [NativeMali 离线编译](gpu/README.md) | 在 Linux 主机上将合成 MTLB 经 Mesa NIR 编译为 Valhall v11 指令，比较两种片元程序，另跑上游内置回归 | Air6 可以提交命令、执行着色器或渲染桌面 |
| [CSF v11 主机编码](gpu/csf.md) | 用计算、顶点、片元着色器生成命令流，检查 Mesa pandecode 输出及跨进程一致性 | GPU 已执行命令、结果正确或屏幕已显示三角形 |

## 快速复现

仓库根目录运行。Python 3.11+，Zig 固定 0.13.0。仅执行 Python 测试时不需要 Zig。

~~~sh
python -B -m unittest discover -v
# 若 PATH 中没有 Zig 0.13.0，可安装在本项目目录：
python -m pip install --target .tools --only-binary=:all: --no-deps ziglang==0.13.0
python -B check.py
~~~

[check.py](check.py) 运行 Python 和 Zig 测试，用 [板型数据](board/opd2613.json) 生成仅供对照的屏幕尺寸和 UFS 主控基址。它编译诊断程序和测试父应用，检查两者的 PE 架构、EFI 子系统和可执行入口，还会核验父应用内嵌的子程序并输出 SHA256。构建不会访问平板。

在已安装 QEMU 和 ArmVirt 固件的 Linux 环境运行 `python3 -B -m vm.run`，实际启动六次 ARM64 虚拟机。详见[复现方法和判定规则](vm/README.md)。

诊断程序优先查询控制台的 Graphics Output Protocol (GOP)，若只能取到第一个可用 GOP，会明确标记来源。只通过 UEFI 文本控制台报告当前模式，不设置显示模式、不读写帧缓冲内容，不操作存储。仅对已知 32 位 RGB/BGR 模式计算实际跨度和空间。模拟测试采用 1984 像素跨度和合成地址，**不代表实机参数**。

## 与上游快照集成

下面四棵树供原有检查使用，放在本仓库的同级目录。新的 [NativeMali 编译测试](gpu/README.md) 只需两个固定版本归档，不使用下面的 mesa-main。仓库不包含上游归档、设备备份或个人日志。

| 同级目录 | 固定版本与用途 |
| --- | --- |
| UniXNU-HEAD | [UniXNU 45d3308](https://github.com/UniXNU/UniXNU/tree/45d3308c932cc32ee3b604900ed4e347a4ba59d1) · 记录校验 |
| uefi-malachite-malachite | [malachite 6504a27](https://github.com/ghidgdsr/uefi-malachite/tree/6504a27a9ad4bdf2535296e9fc306ecc4a4afb45) · 参考板，不用默认分支 |
| NativeMetal-HEAD | [NativeMetal 19d7e70](https://github.com/UniXNU/NativeMetal/tree/19d7e705ad716b3659908a7bc2eb7536de0b65e0) · C++ 解析器与样本 |
| mesa-main | [Mesa 3942883](https://gitlab.freedesktop.org/mesa/mesa/-/tree/3942883ac0861246d0e275082177530b51612afc) · 型号、NIR 编译入口 |

~~~sh
python -X utf8 -B ../UniXNU-HEAD/scripts/porting-record.py check --device .
python -B -m board.compare ../uefi-malachite-malachite
python -B gpu/audit.py
bash gpu/smoke.sh
~~~

最后一条需要 Linux、g++ 和 C++17。在 Windows 可用 WSL。额外执行 `python -B gpu/audit.py --strict` 会因旧 NativeMetal 的 AIR 降级路径上 34 处高通相关标记而返回 1。NativeMali 使用另一套后端；这两项测试的结论不能混用。另见 [图形与板级源码对照](gpu/upstreams.md)。

## 当前边界和下一步

[board.toml](board.toml) 是禁用打包的清单草案，`example=true`，`unselected` 明确表示尚未选定 OS，不是有效的构建目标。[porting.toml](porting.toml) 按上游格式维护 14 个领域的证据和缺项。格式校验不等于整板移植验收。

1. 核对 OPD2613 的启动接口与内存交接约定；QEMU 的虚拟平台不提供这部分信息。
2. 用正确硬件版本的设备树核对 GIC、保留内存、UFS PHY 和显示参数，未证实字段继续保持空值。
3. 核实 MC2 的核心掩码、内存和提交接口；在具备运行条件后验证最小计算任务的同步与回读，再验证渲染。

厂商开发启动与恢复途径未确认。这里的实验不需要提前清空设备或改动启动锁。

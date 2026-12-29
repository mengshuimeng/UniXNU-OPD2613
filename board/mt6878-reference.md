# MT6878 参考设备树：Air6 启动前应核实什么

[OPD2613 实机记录](opd2613.json)中 SoC 为 MT8775，Android 平台为 mt6878。下表是其他机型源码的**核对线索，不是 Air6 内存表**。不应据此写入固件配置，或把空值改为推测值。

## 固定快照

- OPPO Pad Air5 和 OnePlus Pad Go 2 分支的通用 `mt6878.dts` 在 [OPPO 0159a83](https://github.com/oppo-source/android_kernel_modules_oppo_mt6878/blob/0159a835904494dce8a51aabbd6de59be2fdee78/kernel/kernel_device_modules-6.1/arch/arm64/boot/dts/mediatek/mt6878.dts#L29-L34) 与 [OnePlus d80e292](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_mt6878/blob/d80e292a425c101abf5d21786e92ea1433b9a6a1/kernel/kernel_device_modules-6.1/arch/arm64/boot/dts/mediatek/mt6878.dts#L29-L34) 逐字节相同（SHA-256：`75dea169ac8a4a01c121a1086cc3d6132314a39f4264d9ad2b14c169d97e21a8`）。下表厂商行号适用两者，不算两份独立硬件证据。
- [MT6878-Mainline 12f2e9f](https://github.com/MT6878-Mainline/linux/blob/12f2e9f040d0049f3f5ce5a7e53bf5ef27b46422/arch/arm64/boot/dts/mediatek/mt6878.dtsi#L15-L24) 是社区分支；这里的 [板级 DTS](https://github.com/MT6878-Mainline/linux/blob/12f2e9f040d0049f3f5ce5a7e53bf5ef27b46422/arch/arm64/boot/dts/mediatek/mt6878-nothing-tetris.dts#L6-L16) 是 Nothing CMF Phone 1。不能把社区分支当 Linux 官方主线或 Air6 板级数据。

## 交叉核对

| 对象 | 厂商 DTS / 社区 DTSI 行号 | 读到的内容与限制 |
| --- | --- | --- |
| CPU | 109–191 / 58–144 | 两者 8 个 CPU 的 `reg` 为 0 到 0x700、步长 0x100；例如 `cpu@100` 的值却是 0x400。社区给 CPU0–3 标 A78、CPU4–7 标 A55，与 Air6 逻辑编号记录相反。不要按节点名称、顺序或 Android CPU 编号生成 MPIDR。 |
| PSCI、定时器 | 304–307、1470–1478 / 263–266、765–772 | 均声明 PSCI 1.0、SMC；定时器 PPI 同为 13/14/11/10，但厂商写高电平和 13 MHz，社区写低电平且不列频率。必须另核实目标固件交接信息。 |
| GICv3 | [309–320](https://github.com/oppo-source/android_kernel_modules_oppo_mt6878/blob/0159a835904494dce8a51aabbd6de59be2fdee78/kernel/kernel_device_modules-6.1/arch/arm64/boot/dts/mediatek/mt6878.dts#L309-L320) / [282–289](https://github.com/MT6878-Mainline/linux/blob/12f2e9f040d0049f3f5ce5a7e53bf5ef27b46422/arch/arm64/boot/dts/mediatek/mt6878.dtsi#L282-L289) | 同列 GICD 0x0c000000（长度 0x40000）和 GICR 0x0c040000（长度 0x200000）。Air6 两个基址都未知。 |
| UFS | [4760–4773](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_mt6878/blob/d80e292a425c101abf5d21786e92ea1433b9a6a1/kernel/kernel_device_modules-6.1/arch/arm64/boot/dts/mediatek/mt6878.dts#L4760-L4773) / [431–444](https://github.com/MT6878-Mainline/linux/blob/12f2e9f040d0049f3f5ce5a7e53bf5ef27b46422/arch/arm64/boot/dts/mediatek/mt6878.dtsi#L431-L444) | 参考主控 0x112b0000、PHY 0x112a0000、SPI 393。Air6 只确认主控基址。厂商 SoC 总线（3592–3596）用 2+2 个单元，社区（268–273）用 1+1；按直接父节点解码并核对 ranges，不能套用固定宽度。 |
| DRAM、保留区 | [453–478](https://github.com/oppo-source/android_kernel_modules_oppo_mt6878/blob/0159a835904494dce8a51aabbd6de59be2fdee78/kernel/kernel_device_modules-6.1/arch/arm64/boot/dts/mediatek/mt6878.dts#L453-L478) / 774 起 | 厂商静态节点只描述从 0x40000000 开始的 1 GiB，部分保留区仅给出大小、对齐及候选范围。CMF 板级 DTS 45–48 则描述 8 GiB。均非 Air6 容量或可分配内存证明。 |

**显示交接的反例**：[社区保留区](https://github.com/MT6878-Mainline/linux/blob/12f2e9f040d0049f3f5ce5a7e53bf5ef27b46422/arch/arm64/boot/dts/mediatek/mt6878.dtsi#L971-L975)和 [CMF simple-framebuffer](https://github.com/MT6878-Mainline/linux/blob/12f2e9f040d0049f3f5ce5a7e53bf5ef27b46422/arch/arm64/boot/dts/mediatek/mt6878-nothing-tetris.dts#L22-L48) 同起于 0xfe0d0000，但保留区为 0x1f2f000 字节，帧缓冲范围为 0xa08c00 字节，按跨度所需字节数为 1088 × 4 × 2400 = 0x9f6000。三者不能互代。Air6 只有 Android 的 1980×2800；需分别验算实际 GOP 行跨度、整个帧缓冲区间、UEFI 内存描述符和保留区。仅被描述符覆盖并不证明可写或已为显示保留。

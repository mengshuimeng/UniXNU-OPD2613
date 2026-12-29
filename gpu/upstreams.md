# OPD2613：图形与板级适配源码索引

[本机记录](../board/opd2613.json)：MT8775，Android 平台名 `mt6878`，Mali-G615 **MC2**。同 GPU 家族优先对照编译器和命令流；同平台优先核对设备树。下面的链接均固定到特定提交。其他设备的运行结果来自作者记录，不是本机验证。

## 图形：先区分编译、提交和显示

| 项目 | 优先看的接口 | 移植边界 |
| --- | --- | --- |
| [yuannengliang · TB375FC / G615 MC5](https://github.com/yuannengliang/xiaoxin-pad-pro-12.7-2025-ipados27/tree/722aff584fc8e75fd984715a9f695c3e1fa0501e/nativemali/drivers/ipados27-nativemali) | [Valhall 后端](https://github.com/yuannengliang/xiaoxin-pad-pro-12.7-2025-ipados27/blob/722aff584fc8e75fd984715a9f695c3e1fa0501e/nativemali/drivers/ipados27-nativemali/air-to-valhall/src/valhall_pipeline.cpp#L1211-L1315) 把 GPU ID 传给 Mesa，调用 NIR 预处理与着色器编译。[CSF 接口](https://github.com/yuannengliang/xiaoxin-pad-pro-12.7-2025-ipados27/blob/722aff584fc8e75fd984715a9f695c3e1fa0501e/nativemali/drivers/ipados27-nativemali/csf-mali-v11/include/csf_mali_v11/csf_mali_v11_cabi.h#L117-L127) 将批次编码到调用方提供的缓冲区。 | 原生路线首选。编码出 CSF 命令流不代表内核已经提交或 GPU 执行完成。MC5 的核心掩码、供电和内存映射不能移植到 MC2。 |
| [otti83 · TB375FC / MT6897](https://github.com/otti83/hackiOS-TB375FC-pub/blob/c9bd6841142036d6154e95fa5349df5f649ae324/README.md#L27) | 另一条路线：Metal → metal2vulkan → PanVK → [Darwin DRM 适配层](https://github.com/otti83/hackiOS-TB375FC-pub/blob/c9bd6841142036d6154e95fa5349df5f649ae324/src/gpu/MaliMetal-local/darwin-drm/drm_darwin.c#L1032) → IOKit。 | 适合对照内存、同步和提交语义。补丁针对 [Mesa 26.3 分支](https://github.com/otti83/hackiOS-TB375FC-pub/blob/c9bd6841142036d6154e95fa5349df5f649ae324/src/gpu/mesa-patches-26.3/BASE.txt)，不能直接套到 Mesa 27。 |
| [SuperProgramer64 · iPocOS / G615 MC6](https://github.com/SuperProgramer64/iPocOS/blob/0d5bc0410751b6515dadfc9df5b7876e4d5dddf7/docs/hardware-results.md#L3-L9) | 早期走 PanVK，[另一份 DRM 桥](https://github.com/SuperProgramer64/iPocOS/blob/0d5bc0410751b6515dadfc9df5b7876e4d5dddf7/ios16/userland/panthor-drm/panthor.drm.c#L68-L72) 也经 IOKit；作者记录的后期游戏渲染改用 ANGLE、Metal 前端和 Gallium/Panfrost。 | 不能把两个阶段当成同一条已验证路径。单个应用完成渲染不等于整个桌面已加速。 |
| [liimagination · TB375FC](https://github.com/liimagination/UniXNU-tb375fc/blob/ade69035117733ee7903b7c8c0283b107d523efe/porting.toml#L5-L7) | 进度表将 CSF 固件 PING 与 120 Hz 显示分别记录。 | 该版本把 IOUserClient、PanVK 和转译桥列为计划，不能用面板刷新率证明 GPU 吞吐量。 |

## 板级：从参考值回到本机证据

| 固定版本 | 可核对的内容 |
| --- | --- |
| OPPO Pad Air5：[设备树](https://github.com/oppo-source/android_kernel_modules_oppo_mt6878/blob/0159a835904494dce8a51aabbd6de59be2fdee78/kernel/kernel_device_modules-6.1/arch/arm64/boot/dts/mediatek/mt6878.dts#L5261-L5283) · [内核](https://github.com/oppo-source/android_kernel_oppo_mt6878/blob/32a0b9ee41f44b4a737f9c7d6dd2a10f6967c748/Makefile#L2-L4) | Mali 节点列出 JOB、MMU、GPU、EVENT、PWR 五类中断及工作点表。[面板候选](https://github.com/oppo-source/android_kernel_modules_oppo_mt6878/blob/0159a835904494dce8a51aabbd6de59be2fdee78/kernel/kernel_device_modules-6.1/drivers/gpu/drm/panel/x25n11_p_d_a0024_vdo_panel.c#L81-L82) 为 2800×1980，与 Air6 的 Android 尺寸对调，不证明是同一面板。 |
| OnePlus Pad Go 2：[设备树](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_mt6878/blob/d80e292a425c101abf5d21786e92ea1433b9a6a1/kernel/kernel_device_modules-6.1/arch/arm64/boot/dts/mediatek/mt6878.dts#L4760-L4775) · [内核](https://github.com/OnePlusOSS/android_kernel_oneplus_mt6878/blob/cb7a5cb8760ce7d9f4439083d6d6d956078dc1e8/Makefile#L2-L4) | 两份厂商内核为 6.1.134；两份 `mt6878.dts` 逐字节相同，不能当成两次独立硬件验证。 |
| [MT6878-Mainline · 社区 DTSI](https://github.com/MT6878-Mainline/linux/blob/12f2e9f040d0049f3f5ce5a7e53bf5ef27b46422/arch/arm64/boot/dts/mediatek/mt6878.dtsi#L431-L444) | 核对 UFS 主控与 PHY 为不同节点。Air6 仅观测到主控 `0x112b0000`，不能推断 PHY、GIC 或显示保留区。不是 Linux 主线接收证明。 |
| [ZUOH506 · OPPO Pad 6 / OPD2601](https://github.com/ZUOH506/uefi-opd2601/blob/2ecacbaf542d0c03b76c813e6261411d34e45021/overlay/Platforms/OPPO/opd2601Pkg/Drivers/DisplayDxe/DisplayDxe.c#L3-L13) | 参考从固件设备树取得帧缓冲、核验行跨度再提供 GOP 的分工。该实现依赖已初始化的显示链和 MT6991 系列寄存器，不是 Air6 的显示初始化方案。 |

**验收顺序**：离线编译与命令编码 → 本机提交、同步、回读并对照 CPU 参考 → 屏幕输出与合成。每步独立留证。上述仓库不提供 OPD2613 的引导解锁证明；引用源码前应逐文件复核许可、版本与归属。

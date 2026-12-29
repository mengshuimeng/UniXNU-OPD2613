# OPD2613 板级对照

在项目根目录运行（Python 3 标准库，无需连接平板）：

```sh
python -m board.compare ../uefi-malachite-malachite
python -m board.compare ../uefi-malachite-malachite --json
python -m unittest board.test_compare
```

参数是 [uefi-malachite 的 malachite 分支参考树](https://github.com/ghidgdsr/uefi-malachite/tree/6504a27a9ad4bdf2535296e9fc306ecc4a4afb45) 根目录，**不是默认分支**。只读解析 malachite.dsc、UfsMtkDxe.h 和 MemoryMapLib.c 的字面常量，不执行上游脚本，不推导条件编译结果。退出码 0 表示完成对照，2 表示输入错误、缺项、重复定义或参考表与驱动矛盾。仅识别该快照的语法，不是通用 C 或 DSC 解析器。

[opd2613.json](opd2613.json) 只保留去标识的硬件字段。型号与平台来自系统属性，CPU 来自 cpuinfo 和 cpufreq（频率上限），GPU 来自 GLES，屏幕来自 Android 的 wm size，UFS 主控基址来自内核公开的 ufshci 设备路径。页大小是 Android 值。未知字段保留 null，不回填小米参数。

参考快照实测：9 项中平台族与 UFS 主控基址相同，显示尺寸不同，6 项未知。相同不表示 SoC、时钟或存储时序兼容。小米的 1248 像素行跨度容不下本机 1980 像素的未缩放原生行；Android 尺寸不证明引导阶段的实际显示模式。帧缓冲基址的参考值也只是小米显示保留区起点。须独立确认 OPPO 的早期显示、GIC、UFS PHY 和保留内存，不能据此生成固件。

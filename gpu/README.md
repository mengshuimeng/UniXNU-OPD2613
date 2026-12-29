# Mali-G615：主机离线编译与命令编码

**[CSF v11 构建与重放](csf.md)** 使用相同的两个归档。它会重新构建所需的 Mesa v11 编解码模块，不需要先运行下面的编译器测试。

## NativeMali：从合成 MTLB 到 Valhall v11

[实测结果与输出哈希](valhall-verified.md) · [板级与图形项目对照](upstreams.md)

主机测试调用[联想小新 Pad Pro 12.7 2025 项目的编译器](https://github.com/yuannengliang/xiaoxin-pad-pro-12.7-2025-ipados27/tree/722aff584fc8e75fd984715a9f695c3e1fa0501e/nativemali/drivers/ipados27-nativemali/air-to-valhall)，不是只检查字符串或解析文件头。使用上游的 G615 预设 `0xb8a31030`，**不是从 OPD2613 读取的硬件 ID**。没有使用 GPU、平板、Apple SDK、系统着色器或解锁工具。

### 从固定归档构建

在本仓库根目录的 Linux / WSL2 终端操作。准备 Python 3.10+、Mako、PyYAML、Meson 1.9.1、Ninja 1.13.0、GCC/G++ 11、Clang++ 14、binutils、pkg-config、Flex、Bison、m4、tar，以及 libdrm、zlib、zstd、expat 的开发包。Mesa 在临时目录解包，建议使用 Linux 文件系统。归档已有时跳过前四行：

~~~sh
d=../Air6-Upstreams/NativeMali
mkdir -p "$d"
curl -fL https://codeload.github.com/yuannengliang/xiaoxin-pad-pro-12.7-2025-ipados27/zip/722aff584fc8e75fd984715a9f695c3e1fa0501e -o "$d/NativeMali-722aff5.zip"
curl -fL https://gitlab.freedesktop.org/mesa/mesa/-/archive/85fda3b36405/mesa-85fda3b36405.tar.gz -o "$d/mesa-85fda3b36405.tar.gz"
python3 -u -B gpu/valhall.py -j 4 --out build/gpu/valhall-verified
~~~

可用 `--archives DIR` 替换输入目录。脚本先核对[两个归档的 SHA-256](valhall.py)，不匹配即停止；仅提取 NativeMali 的 C++ 文件和头文件。每次都重新构建，不安装驱动或修改上游树。内存紧张可用 `-j 2`。Clang 如果自动选到只有 C 编译器、没有 C++ 头文件的 GCC 版本，用 `NATIVE_CXX="clang++-14 --gcc-toolchain=/path/to/complete/toolchain"` 指向完整工具链。

成功后在输出目录检查 `shader.nir`、`shader.bin`、`shader.disasm` 与 `variant/` 下的对应文件。可在 WSL 单独重跑两个测试程序，不用重编 Mesa：

~~~sh
cd build/gpu/valhall-verified
./valhall_smoke replay
./valhall_smoke replay-v2 --variant
./valhall_regress
~~~

### 代码复用与测试范围

- [上游构建脚本](https://github.com/yuannengliang/xiaoxin-pad-pro-12.7-2025-ipados27/blob/722aff584fc8e75fd984715a9f695c3e1fa0501e/nativemali/drivers/ipados27-nativemali/air-to-valhall/build_host_test.py)依赖作者的 macOS 工作树和预建库。这里直接编译原有 7 个 C++ 源文件，未改写 AIR 降级或 Mesa 指令选择。以 Clang 处理上游头文件中的混合指示初始化语法，并从 Mesa 的编译数据库读取影响结构布局的宏。仅设 `tools=panfrost` 且关闭图形 API 可能只生成 `nir_stub.c.o`；为此启用 GL/softpipe 配置，检查完整 libnir，只构建所需 Ninja 目标。**没有用 softpipe 运行或模拟着色器**。
- 固定 [Mesa 85fda3b](https://gitlab.freedesktop.org/mesa/mesa/-/tree/85fda3b36405bcaea8bffc64aa4f2651dc90770d)，以匹配上游头文件和版本字符串。该版原生型号表没有 G615 专项条目，且没有独立的 libpan-arch-v11 目标。离线编译通过 `pan_arch` 取得架构 11，经 `pan_preprocess_nir`、`pan_shader_compile` 和 `pan_disassemble` 完成；不依赖设备枚举，也未套用联想的 PanVK / Darwin 补丁。C ABI 中沿用的 `ir3_bytes` 在这条路径装的是 Valhall 机器码。
- [主测试](valhall_smoke.cpp)在内存中构造含三个函数的合成 MTLB，开启摘要校验。先检查不存在的函数是否被拒绝且不产生二进制，再检查片元阶段、Mali 反射、二进制长度与摘要、NIR 和反汇编的混合指令。两次独立进程的三份输出必须逐字节一致；只把 `ColorConvert_f32` 从 V1 换到 V2 后三份输出必须全部改变。
- [回归入口](valhall_regress.cpp)调用上游 `test_nativemetal73_port`，要求 8 次成功编译且零失败。包括绝对差、四线程组、内联汇编边界、旧元数据和旧版 MTLB。**不是全量测试**：原入口另需 `scanout_convert.air`、`runtime_examples.air`、`function_constant.air`，这些外部样本未提供，也未测试系统 metallib。

同一架构的着色器编译成功不能验证 MC2 的内存映射、资源描述符、固件或同步。主机上的 [CSF 测试](csf.md) 已能检查编码结果；硬件仍需独立验证。[板级和图形项目对照](upstreams.md)

## 旧 NativeMetal 基线：主机编译与解析

在仓库根目录运行 `bash gpu/smoke.sh`，或在 Windows PowerShell 运行：

~~~powershell
wsl.exe -d Ubuntu-22.04 -- bash gpu/smoke.sh
~~~

可选第一个参数为 NativeMetal 根目录（Linux 路径，相对仓库根或绝对）。
脚本使用 g++ 和 C++17，只编译测试程序及上游 `mtlb_parser.cpp`、`bitcode_reader.cpp`，
产物为 `build/gpu/parser_smoke`。不需要 Mesa、LLVM 库、Metal SDK 或平板。
使用上游 `tests/cleanroom_sibling_mtlb_fixture.hpp` 在内存构造合成 MTLB，
检查三个条目的类型、位码、函数名与非空基本块。Ubuntu 22.04、g++ 11.4 实测：

~~~text
fragment_main bytes=2120 blocks=1
ColorConvert_f32 bytes=1924 blocks=1
ScaleAlpha bytes=1804 blocks=1
PASS: 3 function bodies parsed on host
~~~

这是 C++ 解析器真实编译运行，不是着色器编译或 GPU 硬件验证；未进行函数链接、NIR 降级或 Mali 代码生成。

## 旧 NativeMetal 基线：静态依赖检查

本工具只读两棵源码树，不调用构建系统、驱动、ADB 或网络。Python ≥3.9，仓库根目录执行：

~~~sh
python -B -m unittest discover -s gpu -v
python -B gpu/audit.py
python -B gpu/audit.py --strict
~~~

默认输入为本仓库同级的 [NativeMetal-HEAD](https://github.com/UniXNU/NativeMetal/tree/19d7e705ad716b3659908a7bc2eb7536de0b65e0)
和 [mesa-main](https://gitlab.freedesktop.org/mesa/mesa/-/tree/3942883ac0861246d0e275082177530b51612afc)。
自定义位置用 `--native PATH --mesa PATH` 指向各自项目根目录。测试只使用合成样本。

JSON 中的 `mesa_lines` 为型号表 G615（Valhall 11/8/3）、NIR 编译入口和 Bifrost 调用的行号。
`native_frontend` 列出各入口跟踪到的本地文件和疑似高通依赖，每个文件、行号、符号组合计一次。
上面两个版本的基线：

| 入口 | 连同本地头文件的文件数 | 符号或头文件命中 |
| --- | ---: | ---: |
| mtlb_parser.cpp | 2 | 0 |
| bitcode_reader.cpp | 4 | 0 |
| air_to_nir.cpp | 6 | 34 |

退出码 0 表示找到了 Mesa 的三个源码标记，且两个解析器未命中高通依赖。1 表示检查不满足；2 表示输入错误。
`--strict` 还要求 AIR 降级阶段未命中，因此当前应返回 1。优先拆出编译选项与 bindless 资源描述符映射，而非直接将 IR3 专用 NIR 交给 Mali。

检测会略过注释与普通字符串，跟踪显式本地 include，不求值预处理条件、不解析所有宏、不验证 ABI。
命中数量不是改造行数或复用比例。通过仅代表源码标记符合预期，不代表已编译、执行或已实现 XNU GPU 加速。

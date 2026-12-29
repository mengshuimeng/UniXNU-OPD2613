# Mali-G615：离线着色器前端检查

## 主机编译与解析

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

## 静态依赖检查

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

# NativeMali：主机验证记录

验证对象：[ff3dc55](https://github.com/mengshuimeng/UniXNU-OPD2613/commit/ff3dc55a12755db768d8c8a0073c99373581896a) 的三个构建与测试源文件，文件摘要列在下方。环境：WSL2 Ubuntu 22.04，x86_64。使用 [复现步骤](README.md) 的两个原始归档，从空目录构建。Meson 使用系统 GCC/G++；NativeMali 使用 Clang++ 14，指定完整的 GCC 11 工具链提供 C++ 头和库。

| 同一片元入口，改变被调用函数 | V1（两个独立进程） | V2（一个进程） |
| --- | --- | --- |
| NIR 中逐分量的运算 | 乘 2 再加 0.5 | 乘 3 |
| 反汇编中的算术指令 | FADD.f32、FADD_IMM.f32 | FMA.f32 |
| NIR / 二进制 / 反汇编字节数 | 1522 / 128 / 525 | 1273 / 128 / 421 |
| 工作寄存器 / FAU 槽 | 32 / 14 | 32 / 15 |

两次 V1 的三份输出均相同，换到 V2 后三份输出均不同。指令名来自实际反汇编，测试未把具体优化方式写成硬性要求。另运行上游内置 nm73 子集，**8 次成功编译，0 项失败**；计数包括旧容器中的两个入口，不是 8 个独立应用。缺失函数返回 -4，没有生成机器码。

这是离线编译和输出一致性检查。未运行额外的 Apple AIR 文件、未对着色器数值结果作 GPU 回读，也未在 OPD2613 上运行。预设和联想 MC5 的板级参数不是本机 MC2 的测量值。

## 运行摘录

开头依次为 Python、GCC、Clang、Meson、Ninja 版本，省略路径和逐对象构建进度。下列 SHA-256 指本次输入与输出；不是所有构建环境的通用黄金值。

~~~text
Python 3.10.12
gcc (Ubuntu 11.4.0-1ubuntu1~22.04.5) 11.4.0
Ubuntu clang version 14.0.0-1ubuntu1.1
1.9.1
1.13.0.git.kitware.jobserver-pipe-1
5870cef132dd38da148ca9b2441b61bc7534fc47c0dba94f623fc4877baf9277  gpu/valhall.py
34ad86da6d178dd3d41c8bfabc109dfa48f4cb8d2cc1b61ae0e3ef002a8e3495  gpu/valhall_smoke.cpp
31c11040d5736ca681bbeb645644fc6423d35f0b68295df7e285f0e2131abd16  gpu/valhall_regress.cpp
python3 -u -B gpu/valhall.py -j 4 --out build/gpu/valhall-verified
Verified NativeMali-722aff5.zip: fd8c2aabb206f194e01b8f83adb63d8d4ab30119d41535cb2cec317f6efcbb0e
Verified mesa-85fda3b36405.tar.gz: 4c50258715636fb7aeb7a67d07cff23a33bc0d85f7a4c57f9bd48c6db4e448ff
...
[505/505] Linking target src/panfrost/bifrost_compiler
Building NativeMali and host probes ...
Missing function rejected: status=-4
PASS host-only native_mali target_preset=0xb8a31030 entry=fragment_main stage=1 sibling=v1 bytes=128 disasm_bytes=525 regs=32 fau_slots=14 valid=1
Missing function rejected: status=-4
PASS host-only native_mali target_preset=0xb8a31030 entry=fragment_main stage=1 sibling=v1 bytes=128 disasm_bytes=525 regs=32 fau_slots=14 valid=1
Missing function rejected: status=-4
PASS host-only native_mali target_preset=0xb8a31030 entry=fragment_main stage=1 sibling=v2 bytes=128 disasm_bytes=421 regs=32 fau_slots=15 valid=1
NativeMali compiler: air-to-valhall-v11-mali-g615v11+mesa-85fda3b36405bcaea8bffc64aa4f2651dc90770d
PASS [nm73:abs_diff] air.abs_diff.{s,u}.i32 bytes=256 regs=32
PASS [nm73:quad_cs] all 4 quadgroup sysvals bytes=256 regs=32 uses_subgroups=1
PASS [nm73:quad_fs_ok] fs thread_index+threads_per_quadgroup bytes=128 regs=32
PASS [nm73:quad_fs_reject] air.quadgroup_index_in_threadgroup cleanly rejected in fragment stage
PASS [nm73:quad_fs_reject] air.quadgroups_per_threadgroup cleanly rejected in fragment stage
PASS [nm73:inline_asm_empty] code=30 opaque=1 lowered as no-op (bytes=128)
PASS [nm73:inline_asm_empty] code=28 opaque=0 lowered as no-op (bytes=128)
PASS [nm73:inline_asm_reject] non_empty_asm cleanly rejected (Contract 7)
PASS [nm73:inline_asm_reject] non_empty_constr cleanly rejected (Contract 7)
PASS [nm73:inline_asm_reject] with_arg cleanly rejected (Contract 7)
PASS [nm73:inline_asm_reject] non_void_ret cleanly rejected (Contract 7)
PASS [nm73:md_old_node] MD_OLD_NODE parsed & compiled (bytes=128)
PASS [nm73:mtlb_no_mdsz] 3-fn legacy MTLB without MDSZ verified & compiled (SHA-256 tamper rejected)
nm73 embedded subset: compiled=8 failures=0
a4f83e875af0b02133457604c371904a4a751610329727b5ed42f651789192ed  shader.bin
8d9f986052ae800195f08f81751b1e5f7f624fd4f0edb53a55719288f2ba6709  variant/shader.bin
86a98b63a90a979c90382252101728eea122db1fe1a65fe3042b1cfe9cbc872a  shader.disasm
1a9ca9bf181f5c174805e87971f64fce2a7fa8028a16af6302973dc954626d94  variant/shader.disasm
dd2c909e68820a8c8c87e496a8528641db0bb40e6e65934e3aa8ce6ead8ea841  shader.nir
512f7b1230e6a38f32eeaf276d3c9facce2c0c6cb320f652737b32507a8527dd  variant/shader.nir
PASS: reproducible host-only output; no hardware execution
exit=0
~~~

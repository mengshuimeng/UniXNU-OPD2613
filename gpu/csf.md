# NativeMali CSF v11：离线编码与重放

[已验证的版本、输出大小、SHA-256 和重放记录](csf-verified.md)

**验证目标**：在 Linux x86_64 / WSL2 上，由 NativeMali 编译着色器并生成真实的二进制命令流，再让 Mesa pandecode 读取相同的模拟缓冲区。没有向 GPU 驱动提交命令，也不需要连接平板。这里的“重放”指重跑主机程序并比较文件，不是向硬件回放命令。

## 操作

准备 [主机编译说明](README.md) 中的两个源码归档和工具，另需 Git 和带 LLVM IR 支持的 Clang 14。无需之前的 build 目录。从仓库根目录运行：

~~~sh
python3 -u -B gpu/csf.py -j 4
python3 -u -B gpu/csf.py --replay
~~~

第一条在 Linux 临时目录中解包、构建和测试，成功后才将程序与样本写入 `build/gpu/csf/`。第二条只运行你刚构建的本机程序，以新临时目录中的结果与已有文件对比。可指定 `--archives DIR` 和 `--out DIR`。C、C++ 可分别用 `NATIVE_CC`、`NATIVE_CXX` 指定 Clang 和 Clang++。仅验证 Python 检查逻辑可运行 `python -B -m unittest gpu.test_csf`，这不能代替构建。

## 源码和改动

1. [构建脚本](csf.py)沿用 [valhall.py](valhall.py) 中的归档摘要、完整 NIR 配置和 ABI 宏。只在一次性 Mesa 85fda3b 副本中，从[联想仓库](https://github.com/yuannengliang/xiaoxin-pad-pro-12.7-2025-ipados27/tree/722aff584fc8e75fd984715a9f695c3e1fa0501e/nativemali/panvk-darwin)取 v11.xml 和补丁中 8 个文件的变更：genxml 的 v11 生成与解码分派、lib 的格式和修饰符、G615 型号。没有引入 Darwin 内核接口、Vulkan 或寄存器分配补丁。
2. 原样编译 [descriptors_mali_v11.c、csf_mali_v11_shaders.c 和 csf_mali_v11.c](https://github.com/yuannengliang/xiaoxin-pad-pro-12.7-2025-ipados27/tree/722aff584fc8e75fd984715a9f695c3e1fa0501e/nativemali/drivers/ipados27-nativemali/csf-mali-v11/src)。C++ 测试显式取消 NDEBUG，避免跳过写在 assert 内的调用。Linux 的 libdrm 头文件由 pkg-config 定位。
3. [联想测试](https://github.com/yuannengliang/xiaoxin-pad-pro-12.7-2025-ipados27/blob/722aff584fc8e75fd984715a9f695c3e1fa0501e/nativemali/drivers/ipados27-nativemali/csf-mali-v11/tests/test_csf_mali_v11.cpp)的第 2、4 组依赖未附带的 scanout_convert.air、runtime_examples.air。仅在临时测试副本中，把这两段换成明确的 SKIP，修正汇总及过时的内建着色器计数文案。其余 12 组须逐一输出预期的测试编号，涵盖描述符、blit、清屏、TLS 容量、平铺、时间戳、AFBC、mip、MSAA、通道合并、同步顺序及 ETC/EAC/ASTC。下面的新增测试不冒充原版 2、4。

## 计算与绘制对照

[自编样本](csf_fixture.ll)由 Clang 生成带 AIR 元数据的 LLVM bitcode，不是 Apple 工具链生成的系统文件。[集成测试](csf_smoke.cpp)在 CPU 内存中模拟 GPU 地址空间。把编译出的机器码放入模拟着色器缓冲区，注册反射信息，再用上游批次构造器产生带校验的输入，交给 `nm_csf_mali_v11_emit_batch`。

| 输出前缀 | 输入 | 解码验收 |
| --- | --- | --- |
| grid4、grid8 | 每组 8×1×1 个线程，X 方向分别 4 和 8 组；计算程序写出 i+7 | 各一次 RUN_COMPUTE，作业与局部尺寸、缓冲区和着色器地址正确，两个根命令流恰好相差一个字节 |
| draw | 3 个顶点、64×64 线性 BGRA8 目标；片元程序为上阶段的合成 V1，按顶点输出布局重新编译 | 各一次 RUN_IDVS、RUN_FRAGMENT，按顺序出现，检查三角形模式、数量、目标尺寸和着色器地址 |

- `.csf` 是根命令流；`.slab` 含命令和描述符；`.txt` 为 Mesa 解码。另有三个着色器的 `.bin` 和 `.disasm`。这些不是可刷写文件或可直接提交到硬件的完整资源包。
- 每次测试在两个独立进程中编码，对比全部 15 个文件。二进制不作归一化。Mesa 在解码中附带进程内的 C 指针，仅对文本中形如 `Shader 0x... (GPU VA ...)` 的主机指针替换为 `<host>`，保留模拟 GPU 地址。
- 检查根命令流对齐、范围、尾部保护区和任务计数。错误校验值及仅 512 字节的命令缓冲区必须被拒绝，且不改写输出缓冲区。
- 绑定表按上游 `NM_MALI_BINDLESS_ARGBUF_TABLE_BYTES` 分配 81920 字节。简单缓冲区描述符只填写类型、地址和大小；pandecode 将其未设置的转换格式打印为 `XXX: INVALID RGBA`。测试核对实际地址及作业，不把该字段视为已验证的像素转换支持。

## 还没验证什么

使用上游 G615 预设（包括联想参考核心掩码），而非 Air6 MC2 实测参数。编码成功不证明 GPU 固件可用、任务完成、缓冲区实际写入 i+7 或屏幕出现三角形。实机验收需要独立确认内存映射和缓存一致性，提交后等待完成信号、回读结果并与 CPU 对比。

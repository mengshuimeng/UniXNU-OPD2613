# CSF v11 主机验证记录

验证对象：[229778a](https://github.com/mengshuimeng/UniXNU-OPD2613/commit/229778a2806ee74ce070133f6e474d093fa5d8f7) · [构建说明](csf.md)。在 Ubuntu 22.04 / WSL2 x86_64 上，从两个核验过的归档和空临时目录构建，再从复制到 build 目录的程序独立重跑。**仅验证编码与解码，不表示 GPU 运行或渲染成功。**

| 样本 | 根命令流 | 含描述符的缓冲区已用量 | pandecode 观察 |
| --- | ---: | ---: | --- |
| grid4 | 216 B | 4352 B | RUN_COMPUTE，作业 4×1×1，组内 8×1×1 |
| grid8 | 216 B | 4352 B | RUN_COMPUTE，作业 8×1×1，组内 8×1×1 |
| draw | 496 B | 5696 B | RUN_IDVS 在 RUN_FRAGMENT 前，三角形、3 个顶点、64×64 目标 |

- 两个计算根命令流在偏移 144（从 0 开始）有且只有一字节不同，值从 4 变成 8。缓冲区中的参数也随之改变。错误校验值和 512 字节的小缓冲区均被拒绝，未写入输出。
- 计算、顶点、片元机器码分别为 128、512、128 字节。独立编译的片元摘要与[前次记录](valhall-verified.md)一致。绘制样本使用相同 V1 输入和顶点输出布局重新编译，首条指令由 LD_VAR_IMM 变为 LD_VAR_BUF_IMM，故不要求二进制等同于独立编译结果。
- 两次独立进程间对比 3 份根流、3 份缓冲区、3 份机器码、3 份反汇编和 3 份解码文本。仅解码文本中的主机指针被归一化。已保存的 15 份结果也通过独立重放核对。
- 上游自包含测试 12 组通过。因缺两份外部 AIR，第 2、4 组明确跳过；新增合成测试不计入上游通过数。没有运行平板驱动或读取平板寄存器。

## 运行摘录

开头依次为 Python、GCC、Clang、Meson、Ninja 版本。省略本地路径和部分输出。decode 为归一化前的文本字节数，不是命令流长度。哈希是本次运行的记录，不要求其他架构或工具版本生成逐字节相同的文件。

~~~text
Python 3.10.12
gcc (Ubuntu 11.4.0-1ubuntu1~22.04.5) 11.4.0
Ubuntu clang version 14.0.0-1ubuntu1.1
1.9.1
1.13.0.git.kitware.jobserver-pipe-1
5870cef132dd38da148ca9b2441b61bc7534fc47c0dba94f623fc4877baf9277  gpu/valhall.py
85020e358498c95e1f1491bed61867e0faef5ad8e8d3eef823289368ecfa5ee5  gpu/csf.py
66c2e4bc9195b1783bd621689466dd9ba76cdf680c79880963717c5e37478f2e  gpu/csf_smoke.cpp
0a60f91323c766b4ddfe6a00845b2897df1f36632e130ae9564d8cb78aa88fd7  gpu/csf_fixture.ll
python3 -u -B gpu/csf.py -j 4
Verified NativeMali-722aff5.zip: fd8c2aabb206f194e01b8f83adb63d8d4ab30119d41535cb2cec317f6efcbb0e
Verified mesa-85fda3b36405.tar.gz: 4c50258715636fb7aeb7a67d07cff23a33bc0d85f7a4c57f9bd48c6db4e448ff
...
[PASS] Test 1: Mali v11 Buffer/Texture/Plane/Sampler/MipLayout descriptors
[SKIP] Test 2: missing scanout_convert.air
[PASS] Test 3: All 6 Blit CSF v11 ops (1248B CS, 5952B slab, 21058B pandecode)
[SKIP] Test 4: missing runtime_examples.air
[PASS] Test 5: 0-draw Clear-only RenderPass + Mali-G615 sparse-core TLS growth (11010048 B)
[PASS] Test 6: 16x16 U-interleaved Tiled RT + Sampled Tex + U16 B2T/T2B (10760B pandecode)
[PASS] Test 7: HW Profiler STORE_STATE + Intersect Preload + Tightened BBox (1920x1080 -> 224x192, 27961B pandecode)
[PASS] Test 8: AFBC 16x16 & U-Tiled multi-mip layout + sub-mip exact parity (1088x1856x6=12853248B, hdr0=138240B)
[PASS] Test 9: AFBC 2944x1840 RT + 0-draw TBDR Dirty Resolve (256x192) + AFBC Clear (44389B pandecode)
[PASS] Test 10: Native 0-BO TBDR Bilinear Mipgen AFBC 3728x3016x12 (61 MiB) + TILED sRGB 256x256x9 (214117B pandecode)
[PASS] Test 11: 4x MSAA Planar-Sample Color (2048/1MiB) + D32F_S8 (512/256KiB) + StoreAndMultisampleResolve (16600B pandecode)
[PASS] Test 12: TBDR Render-Pass Coalescing (3 passes -> 1 RUN_FRAGMENT, 0 PreFrameLoad, 5340B pandecode)
[PASS] Test 13: Dual-Scoreboard Tiler/Frag Overlap (frag1<idvs2<finf1<frag2, flushes=2) + VS-tex & VB-alias drains
[PASS] Test 14: Mali-G615 Valhall v11 Hardware ETC2/EAC + ASTC 2D (sRGB/LDR/HDR) (15 cases)
...
host_compute: 128 bytes, 32 registers
host_vertex: 512 bytes, 32 registers
fragment_main: 128 bytes, 32 registers
PASS: bad checksum and 512-byte slab rejected without output
PASS grid4 root=216 slab=4352 decode=155411
PASS grid8 root=216 slab=4352 decode=155411
PASS draw root=496 slab=5696 decode=21084
PASS: simulated buffers only, no GPU submission
PASS grid change: byte offset 144, 4 -> 8
PASS: 15 artifacts matched across processes (host pointers normalized in text)
standalone fragment: a4f83e875af0b02133457604c371904a4a751610329727b5ed42f651789192ed
4e276eca3318dae4b854bcdb22623a36ccb4c25832c44a053c43448a7d6d99f2 host_compute.bin
306ee791fbd0e1f4cf6bda54e8ee7d3a72de2f0ef63763a818d2917e3f809e64 host_vertex.bin
2f8c2627f29af73acdbce5bbfad77c205822d0107367a298f3a98711aafb59dc fragment_main.bin
52526953bd52cc5f761b0c78052a287328d8a344adcadb7074768729347f1756 grid4.csf
c0fa27cf693d3b529eadf54f10427231000cbd93f5856a430d93b09a5a2863e8 grid4.slab
e842bad988641946f5ee1f61acfdc1ae0b12a254c6d4e0365c9d4dd6fc12c5dc grid8.csf
056e347b84b31c0664a851deb4a56ad9fe3066c57776937a890d484091b77df9 grid8.slab
11dcc07bb6ea94a8217f17449e8a9e654ba11c2338315b95a23c77e455109b3c draw.csf
932395abcedc6409eb24e16dccf9796e066d7214e3059e252a0f3d32a1723b33 draw.slab
PASS: offline CSF encoding and pandecode, no hardware execution
exit=0
python3 -u -B gpu/csf.py --replay
...
PASS: replay matches the saved CSF artifacts
exit=0
~~~

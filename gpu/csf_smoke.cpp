// Synthetic, CPU-only NativeMali pipeline. All "GPU addresses" index vectors.
// Reuse only the upstream test's batch writer, fixture reader and Mesa capture.
#ifdef NDEBUG
#error "The NativeMali test helpers require assertions"
#endif
#define main upstream_suite_main
#include "csf_subset.cpp"
#undef main
#include "cleanroom_sibling_mtlb_fixture.hpp"

#include <algorithm>
#include <filesystem>
#include <iostream>
#include <memory>
#include <stdexcept>

namespace fs = std::filesystem;
using Bytes = std::vector<uint8_t>;
constexpr auto chip = NM_AIR_CHIP_MALI_G615_V11;
constexpr size_t MiB = 1u << 20;
constexpr size_t capacity = MiB;
constexpr uint64_t code = 0x105000000ull;
constexpr uint64_t vs = code + 4096, fs_addr = code + 8192;
constexpr uint64_t slab_va = 0x101000000ull, pool_va = 0x106000000ull;
constexpr uint64_t data_va = 0x107000000ull, rt = data_va + 65536;

static void check(bool ok, const std::string &msg) {
    if (!ok) throw std::runtime_error(msg);
}

static void save(const fs::path &path, const void *data, size_t size) {
    std::ofstream out(path, std::ios::binary);
    out.exceptions(std::ios::failbit | std::ios::badbit);
    out.write(static_cast<const char *>(data), size);
    out.close();
}

static Bytes dispatch(uint32_t groups) {
    TestBatchBuilder b;
    b.add_res(1, code, 4096, NM_RES_SHADER_BINARY);
    b.add_res(2, pool_va, NM_MALI_BINDLESS_ARGBUF_TABLE_BYTES, NM_RES_DESCRIPTOR_POOL);
    b.add_res(3, data_va, 4096);
    b.push_cmd(NM_CMD_BIND_COMPUTE_PIPELINE, 0, 0, code);
    b.push_cmd(NM_CMD_SET_COMPUTE_BINDLESS, 0, 0, 0, pool_va);
    // Grid (groups,1,1), local size (8,1,1).
    b.push_cmd(NM_CMD_DISPATCH_COMPUTE, 0, 0, groups | (1ull << 32), 1,
               8ull | (1ull << 32), 1, pool_va);
    return b.finalize();
}

static Bytes draw() {
    TestBatchBuilder b;
    b.add_res(1, vs, 4096, NM_RES_SHADER_BINARY);
    b.add_res(2, fs_addr, 4096, NM_RES_SHADER_BINARY);
    b.add_res(3, rt, 64 * 64 * 4, NM_RES_TEXTURE_2D);
    NmRenderPassBeginPayload pass{};
    pass.render_width = pass.render_height = 64;
    pass.sample_count = pass.color_count = 1;
    auto &color = pass.colors[0];
    color.va = rt;
    color.width = color.height = 64;
    color.stride_bytes = 64 * 4;
    color.pixel_format = NM_FMT_BGRA8_UNORM;
    color.sample_count = 1;
    color.layout = NM_LAYOUT_LINEAR;
    color.load_action = NM_LOAD_ACTION_CLEAR;
    color.store_action = NM_STORE_ACTION_STORE;
    b.push_cmd(NM_CMD_BEGIN_PASS, b.append_payload(&pass, sizeof(pass)), sizeof(pass), 1);
    NmRenderPipelinePayload pso{};
    pso.vs_va = vs;
    pso.fs_va = fs_addr;
    pso.color_write_mask = 15;
    pso.sample_count = 1;
    pso.mrt0_format = color.pixel_format;
    b.push_cmd(NM_CMD_BIND_RENDER_PIPELINE, b.append_payload(&pso, sizeof(pso)),
               sizeof(pso), vs, fs_addr);
    NmViewportScissorPayload vp{};
    vp.width = vp.height = 64;
    vp.scissor_w = vp.scissor_h = 64;
    vp.zfar = 1.0f;
    vp.viewport_count = 1;
    b.push_cmd(NM_CMD_SET_VIEWPORT_SCISSOR, b.append_payload(&vp, sizeof(vp)), sizeof(vp));
    b.push_cmd(NM_CMD_DRAW_PRIMITIVES, 0, 0, NM_PRIM_TRIANGLE_LIST, 3ull << 32, 1);
    b.push_cmd(NM_CMD_END_PASS, 0, 0, 1);
    return b.finalize();
}

static void run(const Bytes &bc, const fs::path &out) {
    fs::create_directories(out);
    Bytes helpers(2 * MiB), slab(capacity + 64), tls(MiB), heap(2 * MiB);
    Bytes heap_ctx(4096), shaders(3 * 4096), pool(NM_MALI_BINDLESS_ARGBUF_TABLE_BYTES), data(MiB);
    NmMaliV11ContextConfig cfg{};
    cfg.gpu_id = chip; // Other defaults are the upstream preset, not Air6 measurements.
    cfg.static_bo_cpu = helpers.data();
    cfg.static_bo_gpu_va = 0x100000000ull;
    cfg.static_bo_size = helpers.size();
    cfg.tls_scratch_va = 0x102000000ull;
    cfg.tls_scratch_size = tls.size();
    cfg.tiler_first_chunk_va = 0x103000000ull;
    cfg.tiler_chunk_size = heap.size();
    cfg.tiler_heap_ctx_va = 0x104000000ull;
    std::unique_ptr<NmMaliV11Context, decltype(&nm_mali_v11_ctx_destroy)>
        ctx(nm_mali_v11_ctx_create(&cfg), nm_mali_v11_ctx_destroy);
    std::unique_ptr<pandecode_context, decltype(&pandecode_destroy_context)>
        decoder(pandecode_create_context(true), pandecode_destroy_context);
    check(ctx && decoder, "CSF or pandecode initialization failed");
    auto map = [&](uint64_t va, Bytes &buf, const char *name) {
        pandecode_inject_mmap(decoder.get(), va, buf.data(), buf.size(), name);
    };
    map(cfg.static_bo_gpu_va, helpers, "static");
    pandecode_inject_mmap(decoder.get(), slab_va, slab.data(), capacity, "slab");
    map(cfg.tls_scratch_va, tls, "tls");
    map(cfg.tiler_first_chunk_va, heap, "heap");
    map(cfg.tiler_heap_ctx_va, heap_ctx, "heap_ctx");
    map(code, shaders, "shaders");
    map(pool_va, pool, "descriptors");
    map(data_va, data, "data");

    NmAirCompiler *raw = nullptr;
    check(nm_air_compiler_create(chip, &raw) == NM_AIR_OK && raw, "no AIR compiler");
    std::unique_ptr<NmAirCompiler, decltype(&nm_air_compiler_destroy)>
        compiler(raw, nm_air_compiler_destroy);
    auto upload = [&](NmAirCompileRequest request, uint32_t stage, uint64_t va) {
        request.flags = NM_AIR_FLAG_BINDLESS | NM_AIR_FLAG_ALLOW_FP16 |
                        NM_AIR_FLAG_CAPTURE_DISASM;
        if (request.metallib_bytes) request.flags |= NM_AIR_FLAG_VERIFY_MTLB_SHA;
        NmAirCompiledShader sh{};
        std::unique_ptr<NmAirCompiledShader, decltype(&nm_air_shader_free)>
            cleanup(&sh, nm_air_shader_free);
        auto status = nm_air_compile(compiler.get(), &request, &sh);
        if (status != NM_AIR_OK) {
            throw std::runtime_error(std::string(request.function_name) + " status=" +
                std::to_string(status) + ": " + (sh.error_detail_utf8 ? sh.error_detail_utf8 : ""));
        }
        auto m = sh.reflection.mali;
        check(m.valid && m.stage == stage && m.gpu_id == chip && sh.ir3_bytes &&
              sh.ir3_byte_count && sh.ir3_byte_count <= 4096 && sh.ir3_byte_count % 8 == 0 &&
              va >= code && va - code <= shaders.size() - 4096, "invalid shader");
        std::memcpy(shaders.data() + (va - code), sh.ir3_bytes, sh.ir3_byte_count);
        check(nm_mali_v11_ctx_register_shader(ctx.get(), va, &m) == NM_EMIT_OK,
              "shader registration failed");
        save(out / (std::string(request.function_name) + ".bin"), sh.ir3_bytes, sh.ir3_byte_count);
        check(sh.disasm_utf8 && sh.disasm_bytes, "no shader disassembly");
        save(out / (std::string(request.function_name) + ".disasm"), sh.disasm_utf8, sh.disasm_bytes);
        std::cout << request.function_name << ": " << sh.ir3_byte_count << " bytes, "
                  << m.work_reg_count << " registers\n";
        return m;
    };

    NmAirCompileRequest req{};
    req.bitcode_bytes = bc.data();
    req.bitcode_size = bc.size();
    req.function_name = "host_compute";
    upload(req, NM_AIR_STAGE_COMPUTE, code);
    req.function_name = "host_vertex";
    auto vertex = upload(req, NM_AIR_STAGE_VERTEX, vs);
    check(vertex.varyings.count != 0, "vertex has no varying");
    using namespace nm_test_fixture;
    auto library = build_synthetic_mtlb({
        {"fragment_main", NM_AIR_STAGE_FRAGMENT, kBcCallerVisRef, sizeof(kBcCallerVisRef)},
        {"ColorConvert_f32", NM_AIR_STAGE_VISIBLE, kBcSiblingV1, sizeof(kBcSiblingV1)},
        {"ScaleAlpha", NM_AIR_STAGE_VISIBLE, kBcTransitiveHelper, sizeof(kBcTransitiveHelper)}
    });
    NmAirCompileRequest frag{};
    frag.function_name = "fragment_main";
    frag.metallib_bytes = library.data();
    frag.metallib_size = library.size();
    frag.vs_varying_layout = &vertex.varyings;
    upload(frag, NM_AIR_STAGE_FRAGMENT, fs_addr);
    check(nm_mali_v11_pack_buffer_descriptor(data_va, 4096,
          reinterpret_cast<uint32_t *>(pool.data())) == NM_EMIT_OK, "buffer descriptor");

    auto emit = [&](const Bytes &batch, size_t limit, NmCsfMaliEmitResult &res) {
        return nm_csf_mali_v11_emit_batch(ctx.get(), batch.data(), batch.size(), 1, 1,
                                         slab.data(), slab_va, limit, &res);
    };
    const auto small = dispatch(4);
    auto invalid = small;
    invalid.at(offsetof(NmCommandBatchHeader, checksum)) ^= 1;
    NmCsfMaliEmitResult result{};
    std::fill(slab.begin(), slab.end(), 0xa5);
    check(emit(invalid, capacity, result) == NM_EMIT_ERR_CHECKSUM_MISMATCH &&
          result.stream_size_bytes == 0, "expected checksum mismatch");
    check(emit(small, 512, result) == NM_EMIT_ERR_OUT_OF_CAPACITY &&
          result.stream_size_bytes == 0, "expected capacity error");
    check(std::all_of(slab.begin(), slab.end(), [](uint8_t b) { return b == 0xa5; }),
          "rejected batch touched output slab");
    std::cout << "PASS: bad checksum and 512-byte slab rejected without output\n";

    auto encode = [&](const Bytes &batch, const std::string &name, bool render) {
        std::fill_n(slab.begin(), capacity, 0);
        NmCsfMaliEmitResult s{};
        auto status = emit(batch, capacity, s);
        check(status == NM_EMIT_OK, name + " encode status=" + std::to_string(status));
        check(std::all_of(slab.begin() + capacity, slab.end(),
              [](uint8_t b) { return b == 0xa5; }), "changed end guard");
        check(s.stream_size_bytes && s.stream_size_bytes % 8 == 0 &&
              s.stream_gpu_va % 8 == 0 &&
              s.slab_used_bytes <= capacity && s.stream_size_bytes <= s.slab_used_bytes &&
              s.stream_gpu_va >= slab_va &&
              s.stream_gpu_va - slab_va <= s.slab_used_bytes - s.stream_size_bytes,
              "invalid CSF range");
        check(s.compute_dispatches == !render && s.render_passes == render &&
              s.draw_calls == render && !s.blit_ops, "unexpected pipeline counters");
        auto start = slab.begin() + (s.stream_gpu_va - slab_va);
        Bytes stream(start, start + s.stream_size_bytes);
        auto text = run_pandecode_capture(decoder.get(), s.stream_gpu_va,
                                          s.stream_size_bytes, chip);
        save(out / (name + ".csf"), stream.data(), stream.size());
        save(out / (name + ".slab"), slab.data(), s.slab_used_bytes);
        save(out / (name + ".txt"), text.data(), text.size());
        assert_contains(text, "REQ_RESOURCE", name.c_str());
        assert_contains(text, "FLUSH_CACHE2", name.c_str());
        if (render) {
            assert_contains(text, "RUN_IDVS", name.c_str());
            assert_contains(text, "RUN_FRAGMENT", name.c_str());
            check(text.find("RUN_IDVS") < text.find("RUN_FRAGMENT"), "draw order");
        } else {
            assert_contains(text, "RUN_COMPUTE", name.c_str());
            assert_contains(text, "Workgroup size", name.c_str());
            assert_contains(text, "Shader @", name.c_str());
        }
        std::cout << "PASS " << name << " root=" << stream.size()
                  << " slab=" << s.slab_used_bytes << " decode=" << text.size() << '\n';
        return stream;
    };
    auto a = encode(small, "grid4", false);
    auto b = encode(dispatch(8), "grid8", false);
    check(a != b, "grid size has no effect on stream");
    encode(draw(), "draw", true);
    std::cout << "PASS: simulated buffers only, no GPU submission\n";
}

int main(int argc, char **argv) {
    if (argc != 3) {
        std::cerr << "usage: csf_smoke csf_fixture.bc OUTPUT_DIRECTORY\n";
        return 2;
    }
    try {
        run(read_file_bytes(argv[1]), argv[2]);
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "FAIL " << e.what() << '\n';
        return 1;
    }
}

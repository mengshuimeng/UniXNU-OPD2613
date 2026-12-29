// Offline NativeMali compiler test. The target ID is an upstream preset,
// not a GPU ID measured on the OPD2613. No device or runtime is used.
#include "air_to_nir/air_to_nir_cabi.h"
#include "air_to_nir/mtlb_parser.hpp"
#include "cleanroom_sibling_mtlb_fixture.hpp"

#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <string_view>

namespace fs = std::filesystem;

static bool save(const fs::path &file, const void *data, size_t size) {
    std::ofstream stream(file, std::ios::binary | std::ios::trunc);
    stream.write(static_cast<const char *>(data), static_cast<std::streamsize>(size));
    stream.close();
    return stream.good();
}

int main(int argc, char **argv) {
    const bool alternate = argc == 3 && std::string_view(argv[2]) == "--variant";
    if ((argc != 2 && !alternate) || !*argv[1]) {
        std::cerr << "usage: valhall_smoke OUTPUT_DIRECTORY [--variant]\n";
        return 2;
    }
    const fs::path out(argv[1]);
    std::error_code ec;
    fs::create_directories(out, ec);
    if (ec) {
        std::cerr << "Output directory: " << ec.message() << '\n';
        return 2;
    }
    constexpr auto chip = NM_AIR_CHIP_MALI_G615_V11;
    NmAirCompiler *raw = nullptr;
    const auto created = nm_air_compiler_create(chip, &raw);
    std::unique_ptr<NmAirCompiler, decltype(&nm_air_compiler_destroy)>
        compiler(raw, nm_air_compiler_destroy);
    if (created != NM_AIR_OK || !compiler || !nm_air_compiler_has_mesa_backend(raw)) {
        std::cerr << "No usable Mesa compiler; create status=" << created << '\n';
        return 1;
    }

    using namespace nm_test_fixture;
    const auto mtlb = build_synthetic_mtlb({
        {"fragment_main", NM_AIR_STAGE_FRAGMENT, kBcCallerVisRef, sizeof(kBcCallerVisRef)},
        {"ColorConvert_f32", NM_AIR_STAGE_VISIBLE,
         alternate ? kBcSiblingV2 : kBcSiblingV1,
         alternate ? sizeof(kBcSiblingV2) : sizeof(kBcSiblingV1)},
        {"ScaleAlpha", NM_AIR_STAGE_VISIBLE, kBcTransitiveHelper, sizeof(kBcTransitiveHelper)}
    });
    NmAirCompileRequest req{};
    req.metallib_bytes = mtlb.data();
    req.metallib_size = mtlb.size();
    req.flags = NM_AIR_FLAG_BINDLESS | NM_AIR_FLAG_ALLOW_FP16 |
                NM_AIR_FLAG_VERIFY_MTLB_SHA | NM_AIR_FLAG_CAPTURE_DISASM |
                NM_AIR_FLAG_CAPTURE_NIR;

    req.function_name = "absent_control";
    NmAirCompiledShader control{};
    const auto rejected = nm_air_compile(raw, &req, &control);
    const bool empty = !control.ir3_bytes && control.ir3_byte_count == 0;
    nm_air_shader_free(&control);
    if (rejected != NM_AIR_ERR_FUNCTION_NOT_FOUND || !empty) {
        std::cerr << "Negative control failed: status=" << rejected << '\n';
        return 1;
    }
    std::cout << "Missing function rejected: status=" << rejected << std::endl;

    req.function_name = "fragment_main";
    NmAirCompiledShader shader{};
    // The C API frees owned buffers but not the caller's stack object.
    std::unique_ptr<NmAirCompiledShader, decltype(&nm_air_shader_free)>
        cleanup(&shader, nm_air_shader_free);
    const auto status = nm_air_compile(raw, &req, &shader);
    if (status != NM_AIR_OK) {
        std::cerr << "Fragment compilation failed: status=" << status << " "
                  << (shader.error_detail_utf8 ? shader.error_detail_utf8 : "") << '\n';
        return 1;
    }
    const auto &r = shader.reflection;
    const auto &m = r.mali;
    // NativeMali retains the original ABI's ir3_* field names for Valhall code.
    const size_t size = shader.ir3_byte_count;
    if (!shader.ir3_bytes || !size || size % 8 || r.binary_bytes != size ||
        !m.valid || m.gpu_id != chip || r.chip_id != chip ||
        m.stage != NM_AIR_STAGE_FRAGMENT || r.stage != m.stage) {
        std::cerr << "Invalid Valhall metadata: valid=" << m.valid << " stage="
                  << m.stage << " gpu=" << m.gpu_id << " bytes=" << size << '\n';
        return 1;
    }
    uint8_t digest[32];
    nm::air::sha256_bytes(shader.ir3_bytes, size, digest);
    if (std::memcmp(digest, r.binary_sha256, sizeof(digest)) != 0) {
        std::cerr << "Shader digest differs from reflection\n";
        return 1;
    }
    if (!shader.nir_utf8 || !shader.nir_bytes || !shader.disasm_utf8 ||
        std::string_view(shader.disasm_utf8, shader.disasm_bytes).find("BLEND.") ==
            std::string_view::npos) {
        std::cerr << "Missing NIR or expected fragment blend instruction\n";
        return 1;
    }
    if (!save(out / "shader.bin", shader.ir3_bytes, size) ||
        !save(out / "shader.nir", shader.nir_utf8, shader.nir_bytes) ||
        !save(out / "shader.disasm", shader.disasm_utf8, shader.disasm_bytes)) {
        std::cerr << "Cannot write Valhall artifacts\n";
        return 2;
    }
    std::cout << "PASS host-only native_mali target_preset=0x" << std::hex << chip
              << std::dec << " entry=" << req.function_name << " stage=" << m.stage
              << " sibling=" << (alternate ? "v2" : "v1")
              << " bytes=" << size << " disasm_bytes=" << shader.disasm_bytes
              << " regs=" << m.work_reg_count << " fau_slots=" << m.fau_total_count
              << " valid=" << m.valid << '\n';
}

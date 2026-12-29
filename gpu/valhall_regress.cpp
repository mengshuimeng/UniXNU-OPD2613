// The embedded tests are static functions. Keep the upstream test body intact;
// its normal main also requires external, non-distributed Apple AIR fixtures.
#define main nativemali_external_fixture_main
#include "test_air_to_valhall.cpp"
#undef main

int main() {
    NmAirCompiler *compiler = nullptr;
    if (nm_air_compiler_create(NM_AIR_CHIP_MALI_G615_V11, &compiler) != NM_AIR_OK ||
        !compiler || !nm_air_compiler_has_mesa_backend(compiler)) {
        if (compiler) nm_air_compiler_destroy(compiler);
        return 1;
    }
    std::printf("NativeMali compiler: %s\n", nm_air_compiler_revision());
    uint32_t count = 0;
    const int failures = test_nativemetal73_port(compiler, count);
    nm_air_compiler_destroy(compiler);
    std::printf("nm73 embedded subset: compiled=%u failures=%d\n", count, failures);
    // Eight successful calls (including two legacy container entries) at
    // this pinned revision. Fewer successes would indicate skipped coverage.
    return (failures || count != 8) ? 1 : 0;
}

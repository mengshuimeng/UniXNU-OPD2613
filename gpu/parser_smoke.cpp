// Test the host-side parsing boundary, without Mesa or a device backend.
#include "air_to_nir/bitcode_reader.hpp"
#include "cleanroom_sibling_mtlb_fixture.hpp"

#include <iostream>

int main() {
    using namespace nm_test_fixture;
    const std::vector<SynthMtlbEntry> inputs = {
        {"fragment_main", 1, kBcCallerVisRef, sizeof(kBcCallerVisRef)},
        {"ColorConvert_f32", 4, kBcSiblingV1, sizeof(kBcSiblingV1)},
        {"ScaleAlpha", 4, kBcTransitiveHelper, sizeof(kBcTransitiveHelper)},
    };
    const auto bytes = build_synthetic_mtlb(inputs);
    nm::air::MtlbArchive archive;
    std::string error;
    if (!nm::air::parse_mtlb(bytes.data(), bytes.size(), true, archive, error) ||
        archive.functions.size() != inputs.size()) {
        std::cerr << "Unexpected MTLB archive: " << error << '\n';
        return 1;
    }
    for (const auto &expected : inputs) {
        const auto *entry = archive.find_function(expected.name);
        if (!entry || !entry->has_bitcode || entry->type != expected.type) {
            std::cerr << "Unexpected MTLB entry: " << expected.name << '\n';
            return 1;
        }
        nm::air::AirModule module;
        if (!nm::air::parse_air_bitcode(entry->bitcode_ptr, entry->bitcode_size, module, error)) {
            std::cerr << expected.name << ": " << error << '\n';
            return 1;
        }
        const auto *fn = module.find_function_by_name(expected.name);
        if (!fn || fn->is_declaration || fn->blocks.empty()) {
            std::cerr << "Missing AIR function body: " << expected.name << '\n';
            return 1;
        }
        std::cout << entry->name << " bytes=" << entry->bitcode_size
                  << " blocks=" << fn->blocks.size() << '\n';
    }
    std::cout << "PASS: " << inputs.size() << " function bodies parsed on host\n";
}

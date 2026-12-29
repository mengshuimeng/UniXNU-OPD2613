//! Synthetic v17 DTB, not an OPD2613 dump or a source of board addresses.
const std = @import("std");
const parse = @import("fdt.zig").parse;
const expect = std.testing.expect;

const names = "compatible\x00#address-cells\x00#size-cells\x00device_type\x00reg\x00status\x00method\x00ranges\x00";

fn word(n: u32) [4]u8 {
    return std.mem.toBytes(std.mem.nativeToBig(u32, n));
}

fn padded(comptime len: usize) usize {
    return std.mem.alignForward(usize, len, 4);
}

fn node(comptime name: []const u8) [4 + padded(name.len + 1)]u8 {
    return word(1) ++ name[0..name.len].* ++ ([_]u8{0} ** (padded(name.len + 1) - name.len));
}

fn prop(comptime key: []const u8, comptime value: []const u8) [12 + padded(value.len)]u8 {
    const off = std.mem.indexOf(u8, names, key ++ "\x00").?;
    return word(3) ++ word(value.len) ++ word(off) ++ value[0..value.len].* ++ ([_]u8{0} ** (padded(value.len) - value.len));
}

pub const tree = blk: {
    @setEvalBranchQuota(50000);
    const end = word(2);
    const body = node("") ++ prop("compatible", "test,board\x00mediatek,mt6878\x00") ++
        prop("#address-cells", &word(2)) ++ prop("#size-cells", &word(2)) ++
        node("memory@100000000") ++ prop("device_type", "memory\x00") ++
        prop("reg", &(word(1) ++ word(0) ++ word(1) ++ word(0x2000))) ++ end ++
        node("cpus") ++ prop("#address-cells", &word(1)) ++ prop("#size-cells", &word(0)) ++
        node("cpu@0") ++ prop("device_type", "cpu\x00") ++ prop("reg", &word(0)) ++ end ++
        node("cpu@1") ++ prop("device_type", "cpu\x00") ++ prop("reg", &word(1)) ++
        prop("status", "disabled\x00") ++ end ++ end ++
        node("psci") ++ prop("compatible", "arm,psci-1.0\x00") ++ prop("method", "smc\x00") ++ end ++
        node("soc") ++ prop("#address-cells", &word(1)) ++ prop("#size-cells", &word(1)) ++
        prop("ranges", "") ++ node("ufshci@112b0000") ++
        prop("compatible", "mediatek,mt8183-ufshci\x00") ++
        prop("reg", &(word(0x112b0000) ++ word(0x2300))) ++ end ++ end ++
        node("intc") ++ prop("compatible", "arm,gic-v3\x00") ++ end ++ end ++ word(9);
    // Header (40), terminating memory reservation (16), structure, strings.
    const strings = 56 + body.len;
    break :blk word(0xd00dfeed) ++ word(strings + names.len) ++ word(56) ++ word(strings) ++
        word(40) ++ word(17) ++ word(16) ++ word(0) ++ word(names.len) ++ word(body.len) ++
        ([_]u8{0} ** 16) ++ body ++ names.*;
};

test "FDT reads two-cell memory size, skips disabled CPUs and checks all compatibles" {
    const report = try parse(&tree);
    try expect(report.cpus == 1 and report.ram_bytes == 0x100002000);
    try expect(report.mt6878 and report.psci == .smc and report.gic == .v3);
}

test "FDT takes UFS reg from the immediate bus and requires an identity mapping" {
    try expect((try parse(&tree)).ufs_base == 0x112b0000);
    var bad = tree;
    const reg = word(0x112b0000) ++ word(0x2300);
    const at = std.mem.indexOf(u8, &bad, &reg).?;
    bad[at..][0..4].* = word(0x112c0000);
    try expect((try parse(&bad)).ufs_base == 0x112c0000);
    const ranges = std.mem.indexOf(u8, &bad, "ranges").?;
    @memcpy(bad[ranges..][0..6], "absent");
    try expect((try parse(&bad)).ufs_base == null);
}

fn reject(bytes: []const u8) !void {
    _ = parse(bytes) catch return;
    return error.AcceptedMalformedTree;
}

test "FDT does not let a second GIC version overwrite the first" {
    var bad = tree;
    const old = "arm,psci-1.0";
    const offset = std.mem.indexOf(u8, &bad, old).?;
    @memcpy(bad[offset..][0..old.len], "arm,gic-400\x00");
    try std.testing.expectError(error.AmbiguousGic, parse(&bad));
}

test "FDT rejects truncation, out-of-range property names and missing end token" {
    try reject(tree[0..39]);
    try reject(tree[0 .. tree.len - 1]);
    var bad = tree;
    bad[72..76].* = word(names.len); // First property's name offset, just past strings.
    try reject(&bad);
    bad = tree;
    const last = tree.len - names.len - 4;
    bad[last..][0..4].* = word(4); // FDT_NOP in place of FDT_END.
    try reject(&bad);
}

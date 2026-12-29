//! Invoke the real probe with a host mock, not a firmware emulator.
const std = @import("std");
const efi = std.os.uefi;
const Gop = efi.protocol.GraphicsOutput;
const probe = @import("main.zig");
const fixture = @import("fdt_test.zig");
const Desc = efi.tables.MemoryDescriptor;
const expect = std.testing.expect;
const eq = std.testing.expectEqual;

var sys: efi.tables.SystemTable = undefined;
var boot: efi.tables.BootServices = undefined;
var output: efi.protocol.SimpleTextOutput = undefined;
var gop: Gop = undefined;
var mode: Gop.Mode = undefined;
var info: Gop.Mode.Info = undefined;
var log: [1024]u8 = undefined;
var used: usize = 0;
var available: bool = true;
var pool: [8192]u8 align(8) = undefined;
var dtb: [4096]u8 align(4096) = undefined;
const fake_fb = 0x180000000; // Keep separate from the host's low test-image address.

fn alloc(_: efi.tables.MemoryType, size: usize, dest: *[*]align(8) u8) callconv(efi.cc) efi.Status {
    if (size > pool.len) return .OutOfResources;
    dest.* = &pool;
    return .Success;
}

fn free(_: [*]align(8) u8) callconv(efi.cc) efi.Status {
    return .Success;
}

fn memoryMap(n: *usize, dest: ?[*]Desc, key: *usize, stride: *usize, version: *u32) callconv(efi.cc) efi.Status {
    stride.* = @sizeOf(Desc);
    version.* = 1;
    key.* = 0;
    const bytes = @sizeOf(Desc) * 2;
    if (n.* < bytes or dest == null) {
        n.* = bytes;
        return .BufferTooSmall;
    }
    n.* = bytes;
    const d = dest.?;
    d[0] = std.mem.zeroes(Desc);
    d[0].type = .MemoryMappedIO;
    d[0].physical_start = fake_fb;
    d[0].number_of_pages = 6000;
    d[1] = std.mem.zeroes(Desc);
    d[1].type = .ACPIReclaimMemory;
    d[1].physical_start = @intFromPtr(&dtb);
    d[1].number_of_pages = 1;
    return .Success;
}

fn write(_: *const efi.protocol.SimpleTextOutput, text: [*:0]const u16) callconv(efi.cc) efi.Status {
    for (std.mem.span(text)) |ch| {
        if (used == log.len or ch > 127) return .BadBufferSize;
        log[used] = @intCast(ch);
        used += 1;
    }
    return .Success;
}

fn locate(id: *align(8) const efi.Guid, _: ?*const anyopaque, ptr: *?*anyopaque) callconv(efi.cc) efi.Status {
    if (!available or !std.meta.eql(id.*, Gop.guid)) return .NotFound;
    ptr.* = &gop;
    return .Success;
}

fn handle(_: efi.Handle, id: *align(8) const efi.Guid, ptr: *?*anyopaque) callconv(efi.cc) efi.Status {
    return locate(id, null, ptr);
}

fn setup() void {
    used = 0;
    available = true;
    info = .{
        .version = 0,
        .horizontal_resolution = 1980,
        .vertical_resolution = 2800,
        .pixel_format = .BlueGreenRedReserved8BitPerColor,
        .pixel_information = std.mem.zeroes(Gop.PixelBitmask),
        .pixels_per_scan_line = 1984,
    };
    mode = .{
        .max_mode = 1,
        .mode = 0,
        .info = &info,
        .size_of_info = @sizeOf(Gop.Mode.Info),
        .frame_buffer_base = fake_fb,
        .frame_buffer_size = 1984 * 2800 * 4,
    };
    gop.mode = &mode;
    output._output_string = write;
    boot.locateProtocol = locate;
    boot.handleProtocol = handle;
    boot.allocatePool = alloc;
    boot.freePool = free;
    boot.getMemoryMap = memoryMap;
    sys.number_of_table_entries = 0;
    sys.console_out_handle = @ptrCast(&output);
    sys.con_out = &output;
    sys.boot_services = &boot;
    efi.system_table = &sys;
}

test "primary console GOP reports padded mode, no framebuffer access" {
    setup();
    try eq(efi.Status.Success, probe.main());
    try expect(std.mem.indexOf(u8, log[0..used], "source=console") != null);
    try expect(std.mem.indexOf(u8, log[0..used], "row_bytes=7936 required=22220800") != null);
    try expect(std.mem.indexOf(u8, log[0..used], "framebuffer_coverage=nonconventional") != null);
    try expect(std.mem.indexOf(u8, log[0..used], "fdt=absent") != null);
}

test "firmware DTB is consumed only from a bounded data descriptor" {
    setup();
    @memcpy(dtb[0..fixture.tree.len], &fixture.tree);
    var tables = [_]efi.tables.ConfigurationTable{.{ .vendor_guid = probe.dtb_guid, .vendor_table = &dtb }};
    sys.configuration_table = &tables;
    sys.number_of_table_entries = tables.len;
    try eq(efi.Status.Success, probe.main());
    try expect(std.mem.indexOf(u8, log[0..used], "fdt=v17 cpus=1") != null);
    try expect(std.mem.indexOf(u8, log[0..used], "dt_mt6878=true ufs_hc_match=same") != null);
    used = 0;
    tables[0].vendor_table = @ptrFromInt(fake_fb); // Simulated MMIO, never dereference.
    try eq(efi.Status.DeviceError, probe.main());
    try expect(std.mem.indexOf(u8, log[0..used], "fdt=rejected reason=UnmappedTable") != null);
    try expect(std.mem.indexOf(u8, log[0..used], "source=console") != null);
    try expect(std.mem.indexOf(u8, log[0..used], "framebuffer_coverage=nonconventional") != null);
}

test "fallback is identified and not taken as panel evidence" {
    setup();
    sys.console_out_handle = null;
    try eq(efi.Status.Success, probe.main());
    try expect(std.mem.indexOf(u8, log[0..used], "source=first-available") != null);
}

test "no GOP, truncated info, non-linear pixels and invalid pitch" {
    setup();
    available = false;
    try eq(efi.Status.NotFound, probe.main());
    setup();
    mode.size_of_info = 1;
    try eq(efi.Status.NotReady, probe.main());
    setup();
    info.pixel_format = .BltOnly;
    try eq(efi.Status.Unsupported, probe.main());
    setup();
    info.pixels_per_scan_line = 1248;
    try eq(efi.Status.BadBufferSize, probe.main());
}

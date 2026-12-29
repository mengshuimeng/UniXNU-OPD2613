//! A diagnostic UEFI application, NOT a firmware image or a bootloader.
const std = @import("std");
const efi = std.os.uefi;
const Gop = efi.protocol.GraphicsOutput;
const geom = @import("geometry.zig");
const memory = @import("memory.zig");
const fdt = @import("fdt.zig");
const profile = @import("profile");

// EFI_DTB_TABLE_GUID, UEFI 2.10 section 4.6.1.3.
pub const dtb_guid = efi.Guid{
    .time_low = 0xb1b621d5,
    .time_mid = 0xf19c,
    .time_high_and_version = 0x41a5,
    .clock_seq_high_and_reserved = 0x83,
    .clock_seq_low = 0x0b,
    .node = .{ 0xd9, 0x15, 0x2c, 0x69, 0xaa, 0xe0 },
};
const Window = struct { base: u64 = 0, size: u64 = 0 };

fn line(comptime fmt: []const u8, args: anytype) efi.Status {
    const out = efi.system_table.con_out orelse return .NotReady;
    var buf: [200]u8 = undefined;
    const text = std.fmt.bufPrint(&buf, fmt ++ "\r\n", args) catch return .BadBufferSize;
    var wide: [201:0]u16 = undefined;
    for (text, 0..) |c, i| wide[i] = c;
    wide[text.len] = 0;
    return out.outputString(&wide);
}

fn readTree(bs: *efi.tables.BootServices) !?fdt.Report {
    const table = efi.system_table;
    if (table.number_of_table_entries == 0) return null;
    if (table.number_of_table_entries > 4096) return error.TooManyTables;
    var found: ?*anyopaque = null;
    for (table.configuration_table[0..table.number_of_table_entries]) |entry| {
        if (!std.meta.eql(entry.vendor_guid, dtb_guid)) continue;
        if (found != null) return error.DuplicateTree;
        found = entry.vendor_table;
    }
    const raw = found orelse return null;
    const addr = @intFromPtr(raw);
    if (addr % 8 != 0) return error.UnalignedTable;
    const available = try memory.tableWindow(bs, addr);
    const ptr: [*]const u8 = @ptrCast(raw);
    return try fdt.parse(ptr[0..@min(fdt.limit, available)]);
}

fn platform(bs: *efi.tables.BootServices) efi.Status {
    const dt = readTree(bs) catch |err| {
        _ = line("fdt=rejected reason={s}", .{@errorName(err)});
        return .DeviceError;
    } orelse return line("fdt=absent", .{});
    if (line("fdt=v17 cpus={d} ram_bytes={d} psci={s} gic={s}", .{
        dt.cpus, dt.ram_bytes, @tagName(dt.psci), @tagName(dt.gic),
    }) != .Success) return .DeviceError;
    const match: []const u8 = if (dt.ufs_base) |base|
        (if (base == profile.ufs_base) "same" else "different")
    else
        "unknown";
    return line("dt_mt6878={} ufs_hc_match={s}", .{ dt.mt6878, match });
}

pub fn main() efi.Status {
    const bs = efi.system_table.boot_services orelse return .NotReady;
    if (line("OPD2613 UEFI probe / observation only", .{}) != .Success) return .DeviceError;
    // A rejected DTB does not invalidate independent GOP/map observations.
    const platform_status = platform(bs);
    var window = Window{};
    const graphics = inspectGraphics(&window);
    // Observe the map on the BLT-only and headless paths too. Retain no keys.
    const map = memory.observe(bs, window.base, window.size) catch |err| {
        _ = line("map=rejected reason={s}", .{@errorName(err)});
        return .DeviceError;
    };
    if (line("map_entries={d} stride={d} conventional_pages={d}", .{
        map.entries, map.stride, map.conventional_pages,
    }) != .Success) return .DeviceError;
    if (line("framebuffer_coverage={s}", .{@tagName(map.coverage)}) != .Success) return .DeviceError;
    return if (platform_status == .Success) graphics else .DeviceError;
}

fn inspectGraphics(window: *Window) efi.Status {
    const table = efi.system_table;
    const bs = table.boot_services orelse return .NotReady;
    var ptr: ?*anyopaque = null;
    var source: []const u8 = "console";
    if (table.console_out_handle) |handle| {
        if (bs.handleProtocol(handle, &Gop.guid, &ptr) != .Success) ptr = null;
    }
    if (ptr == null) {
        // A fallback GOP need not belong to the internal panel.
        source = "first-available";
        const status = bs.locateProtocol(&Gop.guid, null, &ptr);
        if (status != .Success) {
            _ = line("GOP unavailable: 0x{x}", .{@intFromEnum(status)});
            return status;
        }
    }
    const gop: *const Gop = @ptrCast(@alignCast(ptr orelse return .NotFound));
    const mode = gop.mode;
    if (mode.mode >= mode.max_mode or mode.size_of_info < @sizeOf(Gop.Mode.Info)) {
        _ = line("GOP mode unavailable or truncated", .{});
        return .NotReady;
    }
    const info = mode.info;
    const m = geom.Mode{
        .width = info.horizontal_resolution,
        .height = info.vertical_resolution,
        .pitch_px = info.pixels_per_scan_line,
        .format = @intFromEnum(info.pixel_format),
        .base = mode.frame_buffer_base,
        .size = mode.frame_buffer_size,
    };
    if (line("source={s} mode={d} {d}x{d} pitch_px={d} format={d}", .{
        source, mode.mode, m.width, m.height, m.pitch_px, m.format,
    }) != .Success) return .DeviceError;
    if (line("base=0x{x} bytes={d} android_match={s}", .{
        m.base, m.size, @tagName(geom.compare(m, profile.width, profile.height)),
    }) != .Success) return .DeviceError;
    const r = geom.layout(m) catch |err| {
        _ = line("layout not confirmed: {s}", .{@errorName(err)});
        return if (err == error.UnsupportedFormat) .Unsupported else .BadBufferSize;
    };
    window.* = .{ .base = m.base, .size = m.size };
    return line("row_bytes={d} required={d} end_exclusive=0x{x}", .{
        r.row_bytes, r.required, r.end_exclusive,
    });
}

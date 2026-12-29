//! A diagnostic UEFI application, NOT a firmware image or a bootloader.
const std = @import("std");
const efi = std.os.uefi;
const Gop = efi.protocol.GraphicsOutput;
const geom = @import("geometry.zig");
const profile = @import("profile");

fn line(comptime fmt: []const u8, args: anytype) efi.Status {
    const out = efi.system_table.con_out orelse return .NotReady;
    var buf: [200]u8 = undefined;
    const text = std.fmt.bufPrint(&buf, fmt ++ "\r\n", args) catch return .BadBufferSize;
    var wide: [201:0]u16 = undefined;
    for (text, 0..) |c, i| wide[i] = c;
    wide[text.len] = 0;
    return out.outputString(&wide);
}

pub fn main() efi.Status {
    const table = efi.system_table;
    const bs = table.boot_services orelse return .NotReady;
    if (line("OPD2613 GOP probe / observation only", .{}) != .Success) return .DeviceError;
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
    return line("row_bytes={d} required={d} end_exclusive=0x{x}", .{
        r.row_bytes, r.required, r.end_exclusive,
    });
}

//! Pure checks for the current UEFI GOP mode. No framebuffer dereferences.
const std = @import("std");

pub const Mode = struct {
    width: u32,
    height: u32,
    pitch_px: u32,
    format: u32,
    base: u64,
    size: u64,
};

pub const Layout = struct { row_bytes: u64, required: u64, end_exclusive: u64 };

pub fn layout(m: Mode) !Layout {
    // EFI pixel formats 0 and 1 have four bytes per pixel. Do not guess
    // a byte width for PixelBitMask; PixelBltOnly has no direct scanout.
    if (m.format > 1) return error.UnsupportedFormat;
    if (m.width == 0 or m.height == 0) return error.Empty;
    if (m.pitch_px < m.width) return error.ShortPitch;
    if (m.base == 0) return error.MissingBase;
    const row = @as(u64, m.pitch_px) * 4;
    const required = try std.math.mul(u64, row, m.height);
    if (required > m.size) return error.ShortBuffer;
    const end = try std.math.add(u64, m.base, m.size);
    return .{ .row_bytes = row, .required = required, .end_exclusive = end };
}

pub const Orientation = enum { same, transposed, different };
pub fn compare(m: Mode, width: u32, height: u32) Orientation {
    if (m.width == width and m.height == height) return .same;
    if (m.width == height and m.height == width) return .transposed;
    return .different;
}

// Synthetic addresses and pitch, not measurements of the OPPO panel.
const fixture = Mode{
    .width = 1980,
    .height = 2800,
    .pitch_px = 1984,
    .format = 1,
    .base = 0x1000,
    .size = 1984 * 2800 * 4,
};

test "padded pitch counts toward span" {
    const r = try layout(fixture);
    try std.testing.expectEqual(@as(u64, 7936), r.row_bytes);
    try std.testing.expectEqual(@as(u64, 22220800), r.required);
    try std.testing.expectEqual(fixture.base + fixture.size, r.end_exclusive);
}

test "the reference phone pitch cannot hold a native OPD2613 row" {
    var m = fixture;
    m.pitch_px = 1248;
    try std.testing.expectError(error.ShortPitch, layout(m));
}

test "reject empty, missing and short buffers" {
    var m = fixture;
    m.size -= 1;
    try std.testing.expectError(error.ShortBuffer, layout(m));
    m.base = 0;
    try std.testing.expectError(error.MissingBase, layout(m));
    m.height = 0;
    try std.testing.expectError(error.Empty, layout(m));
}

test "bitmask and blt-only modes do not imply linear 32-bit pixels" {
    var m = fixture;
    m.format = 2;
    try std.testing.expectError(error.UnsupportedFormat, layout(m));
    m.format = 3;
    try std.testing.expectError(error.UnsupportedFormat, layout(m));
}

test "check both span and physical end for overflow" {
    var m = fixture;
    m.base = std.math.maxInt(u64) - 42;
    try std.testing.expectError(error.Overflow, layout(m));
    m.pitch_px = std.math.maxInt(u32);
    m.height = std.math.maxInt(u32);
    try std.testing.expectError(error.Overflow, layout(m));
}

test "never force the Android orientation on firmware" {
    try std.testing.expectEqual(Orientation.same, compare(fixture, 1980, 2800));
    try std.testing.expectEqual(Orientation.transposed, compare(fixture, 2800, 1980));
    try std.testing.expectEqual(Orientation.different, compare(fixture, 1220, 2712));
}

//! VM-only parent image. The child is the exact PE file produced by check.py.
//! Do not rely on the child's own log to decide what it actually returned.
const std = @import("std");
const efi = std.os.uefi;
const child = @embedFile("probe_efi");

fn report(stage: []const u8, status: efi.Status) efi.Status {
    const out = efi.system_table.con_out orelse return .NotReady;
    var msg: [72]u8 = undefined;
    const text = std.fmt.bufPrint(&msg, "OPD2613-VM {s}=0x{x}\r\n", .{
        stage, @intFromEnum(status),
    }) catch return .BadBufferSize;
    var wide: [73:0]u16 = undefined;
    for (text, 0..) |c, i| wide[i] = c;
    wide[text.len] = 0;
    return out.outputString(&wide);
}

pub fn main() efi.Status {
    const bs = efi.system_table.boot_services orelse return .NotReady;
    var handle: ?efi.Handle = null;
    const loaded = bs.loadImage(false, efi.handle, null, child.ptr, child.len, &handle);
    if (report("LoadImage", loaded) != .Success) return .DeviceError;
    if (loaded != .Success) return loaded;
    const result = bs.startImage(handle orelse return .NotFound, null, null);
    if (report("StartImage", result) != .Success) return .DeviceError;
    return result;
}

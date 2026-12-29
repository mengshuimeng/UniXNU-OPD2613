//! Bounded, allocation-free reader of selected properties in a v17 flattened DT.
//! This is an inventory, not a DTB validator, memory allocator or MMIO driver.
const std = @import("std");

fn eq(a: []const u8, b: []const u8) bool {
    return std.mem.eql(u8, a, b);
}

pub const limit = 4 * 1024 * 1024;
pub const Report = struct {
    cpus: usize = 0,
    ram_bytes: u64 = 0,
    psci: enum { absent, smc, hvc, unknown } = .absent,
    gic: enum { unknown, v2, v3 } = .unknown,
    mt6878: bool = false,
    ufs_base: ?u64 = null,
};

const Node = struct {
    enabled: bool = true,
    cpus_node: bool = false,
    cpu_child: bool = false,
    device: []const u8 = "",
    compat: []const u8 = "",
    method: []const u8 = "",
    reg: []const u8 = "",
    addr_cells: u32 = 2,
    size_cells: u32 = 1,
    identity: bool = false,
    has_children: bool = false,

    fn prop(self: *Node, name: []const u8, data: []const u8) !void {
        if (self.has_children) return error.LateProperty;
        if (eq(name, "status")) {
            self.enabled = self.enabled and (eq(data, "ok\x00") or eq(data, "okay\x00"));
        } else if (eq(name, "device_type")) {
            self.device = data;
        } else if (eq(name, "compatible")) {
            if (data.len == 0 or data[data.len - 1] != 0) return error.BadCompatible;
            self.compat = data;
        } else if (eq(name, "reg")) {
            self.reg = data;
        } else if (eq(name, "method")) {
            self.method = data;
        } else if (eq(name, "ranges")) {
            self.identity = data.len == 0;
        } else if (eq(name, "#address-cells") or eq(name, "#size-cells")) {
            if (data.len != 4) return error.BadCells;
            const n = try word(data, 0);
            if (name[1] == 'a') self.addr_cells = n else self.size_cells = n;
        }
    }

    fn has(self: Node, key: []const u8) bool {
        var items = std.mem.tokenizeScalar(u8, self.compat, 0);
        while (items.next()) |s| if (eq(s, key)) return true;
        return false;
    }

    fn collect(self: Node, parents: []const Node, report: *Report) !void {
        if (!self.enabled) return;
        if (parents.len == 0) {
            report.mt6878 = self.has("mediatek,mt6878") or self.has("mediatek,MT6878");
            return;
        }
        if (self.cpu_child and eq(self.device, "cpu\x00")) report.cpus += 1;
        if (self.has("arm,psci") or self.has("arm,psci-0.2") or self.has("arm,psci-1.0")) {
            if (report.psci != .absent) return error.DuplicatePsci;
            report.psci = if (eq(self.method, "hvc\x00")) .hvc else if (eq(self.method, "smc\x00")) .smc else .unknown;
        }
        const v3 = self.has("arm,gic-v3");
        const v2 = self.has("arm,cortex-a15-gic") or self.has("arm,gic-400");
        if ((v3 and (v2 or report.gic == .v2)) or (v2 and report.gic == .v3))
            return error.AmbiguousGic;
        if (v3) report.gic = .v3;
        if (v2) report.gic = .v2;
        const ram = parents.len == 1 and eq(self.device, "memory\x00");
        const ufs = self.has("mediatek,mt8183-ufshci") or self.has("mediatek,mt6878-ufshci") or self.has("jedec,ufs-2.0");
        if ((!ram and !ufs) or self.reg.len == 0) return;
        // Do not treat a bus-local register address as physical. Only the
        // root and explicit empty ranges along the whole path are accepted.
        if (ufs) for (parents[1..]) |bus| if (!bus.identity) return;
        const bus = parents[parents.len - 1];
        if (bus.addr_cells < 1 or bus.addr_cells > 2 or bus.size_cells < 1 or bus.size_cells > 2)
            return error.UnsupportedCells;
        const addr_len: usize = 4 * bus.addr_cells;
        const step = addr_len + 4 * bus.size_cells;
        if (self.reg.len % step != 0) return error.BadReg;
        var pos: usize = 0;
        while (pos < self.reg.len) : (pos += step) {
            const start = try cells(self.reg[pos..][0..addr_len]);
            const size = try cells(self.reg[pos + addr_len ..][0 .. step - addr_len]);
            _ = try std.math.add(u64, start, size);
            if (ram) report.ram_bytes = try std.math.add(u64, report.ram_bytes, size);
            if (ufs and pos == 0 and size != 0) {
                if (report.ufs_base != null) return error.AmbiguousUfs;
                report.ufs_base = start;
            }
        }
    }
};

fn word(b: []const u8, pos: usize) !u32 {
    if (pos > b.len or b.len - pos < 4) return error.Truncated;
    return std.mem.readInt(u32, b[pos..][0..4], .big);
}

fn cells(b: []const u8) !u64 {
    if (b.len == 4) return try word(b, 0);
    if (b.len == 8) return std.mem.readInt(u64, b[0..8], .big);
    return error.BadCells;
}

fn stringAt(b: []const u8, pos: usize) ![]const u8 {
    if (pos >= b.len) return error.BadString;
    const end = std.mem.indexOfScalarPos(u8, b, pos, 0) orelse return error.BadString;
    return b[pos..end];
}

pub fn parse(bytes: []const u8) !Report {
    if (bytes.len < 40 or try word(bytes, 0) != 0xd00dfeed) return error.BadHeader;
    const total: usize = try word(bytes, 4);
    if (total < 40 or total > bytes.len or total > limit) return error.BadSize;
    if (try word(bytes, 20) != 17 or try word(bytes, 24) > 17) return error.BadVersion;
    const off: usize = try word(bytes, 8);
    const names: usize = try word(bytes, 12);
    const len: usize = try word(bytes, 36);
    const name_len: usize = try word(bytes, 32);
    if (off < 40 or off % 4 != 0 or off > total or len > total - off or
        names < off + len or names > total or name_len > total - names) return error.BadSections;
    const data = bytes[off..][0..len];
    const strings = bytes[names..][0..name_len];
    var stack: [32]Node = undefined;
    var depth: usize = 0;
    var closed = false;
    var report = Report{};
    var pos: usize = 0;
    while (pos < data.len) {
        const token = try word(data, pos);
        pos += 4;
        switch (token) {
            1 => { // FDT_BEGIN_NODE
                if (closed or depth == stack.len) return error.BadDepth;
                const name = try stringAt(data, pos);
                if ((depth == 0) != (name.len == 0)) return error.BadNodeName;
                pos = std.mem.alignForward(usize, pos + name.len + 1, 4);
                if (depth > 0) stack[depth - 1].has_children = true;
                stack[depth] = .{
                    .enabled = depth == 0 or stack[depth - 1].enabled,
                    .cpus_node = depth == 1 and eq(name, "cpus"),
                    .cpu_child = depth == 2 and stack[1].cpus_node,
                };
                depth += 1;
            },
            2 => { // FDT_END_NODE
                if (depth == 0) return error.BadDepth;
                depth -= 1;
                try stack[depth].collect(stack[0..depth], &report);
                closed = depth == 0;
            },
            3 => { // FDT_PROP
                if (depth == 0) return error.BadDepth;
                const size: usize = try word(data, pos);
                const name = try stringAt(strings, try word(data, pos + 4));
                pos += 8;
                if (size > data.len - pos) return error.Truncated;
                try stack[depth - 1].prop(name, data[pos..][0..size]);
                pos = std.mem.alignForward(usize, pos + size, 4);
            },
            4 => {}, // FDT_NOP
            9 => {
                if (!closed or pos != data.len) return error.BadEnd;
                return report;
            },
            else => return error.BadToken,
        }
    }
    return error.MissingEnd;
}

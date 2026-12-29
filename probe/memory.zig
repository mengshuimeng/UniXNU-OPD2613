//! Boot-services snapshot only. Does not read the physical addresses it reports,
//! change their attributes, retain a map key, or call ExitBootServices.
const std = @import("std");
const efi = std.os.uefi;
const Descriptor = efi.tables.MemoryDescriptor;
const page = 4096; // UEFI pages, independent of the guest OS page size.
const max_capacity = 8 * 1024 * 1024;

pub const Coverage = enum { unavailable, conventional, nonconventional, mixed, unmapped, partial };
pub const Report = struct {
    entries: usize,
    stride: usize,
    conventional_pages: u64,
    coverage: Coverage,
};
const Snapshot = struct { report: Report, table_bytes: u64 };

fn classify(size: u64, covered: u64, conventional: u64) Coverage {
    if (size == 0) return .unavailable;
    if (covered == 0) return .unmapped;
    if (covered < size) return .partial;
    if (conventional == 0) return .nonconventional;
    if (conventional == size) return .conventional;
    return .mixed;
}

const Span = struct {
    start: u64,
    end: u64,
    conventional: bool,

    fn before(_: void, a: Span, b: Span) bool {
        return a.start < b.start;
    }
};

// Consume the private pool copy. Compact forwards, then sort without a second
// allocation: UEFI maps need not be ordered, and their records can have padding.
fn analyze(bytes: []align(8) u8, stride: usize, base: u64, size: u64) !Snapshot {
    comptime std.debug.assert(@sizeOf(Span) <= @sizeOf(Descriptor));
    if (stride < @sizeOf(Descriptor) or bytes.len == 0 or bytes.len % stride != 0)
        return error.InvalidMap;
    if ((base == 0) != (size == 0)) return error.InvalidFramebuffer;
    const limit = try std.math.add(u64, base, size);
    const entries = bytes.len / stride;
    const spans: [*]Span = @ptrCast(bytes.ptr);
    var window: u64 = 0;
    for (0..entries) |i| {
        const d = std.mem.bytesToValue(Descriptor, bytes[i * stride ..][0..@sizeOf(Descriptor)]);
        if (d.number_of_pages == 0 or d.physical_start % page != 0)
            return error.InvalidDescriptor;
        const length = try std.math.mul(u64, d.number_of_pages, page);
        const end = try std.math.add(u64, d.physical_start, length);
        if (d.physical_start <= base and base < end and !d.attribute.rp) {
            switch (d.type) {
                .ACPIReclaimMemory, .BootServicesData, .RuntimeServicesData, .LoaderData => window = end - base,
                else => {},
            }
        }
        spans[i] = .{
            .start = d.physical_start,
            .end = end,
            .conventional = d.type == .ConventionalMemory,
        };
    }
    std.sort.heap(Span, spans[0..entries], {}, Span.before);
    var pages: u64 = 0;
    var prev_end: u64 = 0;
    var covered: u64 = 0;
    var conventional: u64 = 0;
    for (spans[0..entries]) |s| {
        if (s.start < prev_end) return error.OverlappingDescriptors;
        prev_end = s.end;
        // Disjoint intervals bound both sums by the address space.
        if (s.conventional) pages += (s.end - s.start) / page;
        const from = @max(base, s.start);
        const to = @min(limit, s.end);
        if (from >= to) continue;
        covered += to - from;
        if (s.conventional) conventional += to - from;
    }
    return .{
        .table_bytes = window,
        .report = .{
            .entries = entries,
            .stride = stride,
            .conventional_pages = pages,
            .coverage = classify(size, covered, conventional),
        },
    };
}

/// base=0,size=0 means no linear framebuffer. Other inputs describe its full
/// advertised byte range. Nonconventional does NOT establish ownership or use.
pub fn observe(bs: *efi.tables.BootServices, base: u64, size: u64) !Report {
    return (try snapshot(bs, base, size)).report;
}

/// Restrict a firmware-supplied table to the single readable data descriptor
/// that contains it. This is an upper bound, not the table's actual length.
pub fn tableWindow(bs: *efi.tables.BootServices, addr: u64) !usize {
    if (addr == 0 or addr == std.math.maxInt(u64)) return error.UnmappedTable;
    const window = (try snapshot(bs, addr, 1)).table_bytes;
    if (window == 0) return error.UnmappedTable;
    return std.math.cast(usize, window) orelse error.UnmappedTable;
}

fn snapshot(bs: *efi.tables.BootServices, base: u64, size: u64) !Snapshot {
    var needed: usize = 0;
    var key: usize = 0;
    var stride: usize = 0;
    var version: u32 = 0;
    if (bs.getMemoryMap(&needed, null, &key, &stride, &version) != .BufferTooSmall or needed == 0)
        return error.MapQueryFailed;
    for (0..4) |_| {
        // Allocating the pool can itself split the map. Size fields from the
        // probe call other than "needed" must not be relied on.
        if (needed > max_capacity - page) return error.MapTooLarge;
        const capacity = needed + page;
        var pool: [*]align(8) u8 = undefined;
        if (bs.allocatePool(.LoaderData, capacity, &pool) != .Success)
            return error.MapAllocationFailed;
        needed = capacity;
        stride = 0;
        version = 0;
        const status = bs.getMemoryMap(&needed, @ptrCast(pool), &key, &stride, &version);
        if (status == .BufferTooSmall) {
            if (bs.freePool(pool) != .Success) return error.MapFreeFailed;
            if (needed <= capacity) return error.InvalidMap;
            continue;
        }
        const result = if (status != .Success)
            error.MapReadFailed
        else if (needed > capacity)
            error.InvalidMap
        else if (version != 1)
            error.UnsupportedDescriptorVersion
        else
            analyze(pool[0..needed], stride, base, size);
        if (bs.freePool(pool) != .Success) return error.MapFreeFailed;
        return result;
    }
    return error.MapUnstable;
}

const eq = std.testing.expectEqual;
const fails = std.testing.expectError;

fn put(bytes: []u8, start: u64, pages: u64, kind: efi.tables.MemoryType) void {
    var d = std.mem.zeroes(Descriptor);
    d.physical_start = start;
    d.number_of_pages = pages;
    d.type = kind;
    @memcpy(bytes[0..@sizeOf(Descriptor)], std.mem.asBytes(&d));
}

test "unsorted padded descriptors cover adjacent ranges, not the intervening hole" {
    for ([_]usize{ @sizeOf(Descriptor), 48, 64 }) |stride| {
        var storage: [3 * 64]u8 align(8) = undefined;
        const buf = storage[0 .. 3 * stride];
        const Case = struct { start: u64, length: u64, expected: Coverage };
        for ([_]Case{
            .{ .start = 0, .length = 0, .expected = .unavailable },
            .{ .start = page + 1, .length = page - 1, .expected = .conventional },
            .{ .start = 2 * page, .length = page, .expected = .nonconventional },
            .{ .start = 2 * page - 1, .length = 2, .expected = .mixed },
            .{ .start = 3 * page, .length = page, .expected = .unmapped },
            .{ .start = page, .length = 4 * page, .expected = .partial },
        }) |c| {
            @memset(buf, 0xaa);
            put(buf, 2 * page, 1, .MemoryMappedIO);
            put(buf[stride..], 4 * page, 5, .ConventionalMemory);
            put(buf[2 * stride ..], page, 1, .ConventionalMemory);
            const r = (try analyze(buf, stride, c.start, c.length)).report;
            try eq(c.expected, r.coverage);
            try eq(stride, r.stride);
            try eq(3, r.entries);
            try eq(6, r.conventional_pages);
        }
    }
}

test "reject malformed maps, overlaps, missing ranges and arithmetic overflow" {
    var buf: [96]u8 align(8) = undefined;
    try fails(error.InvalidMap, analyze(&buf, 0, 0, 0));
    try fails(error.InvalidMap, analyze(&buf, 32, 0, 0));
    try fails(error.InvalidMap, analyze(buf[0..95], 48, 0, 0));
    try fails(error.InvalidMap, analyze(buf[0..0], 48, 0, 0));
    try fails(error.InvalidFramebuffer, analyze(&buf, 48, 0, page));
    try fails(error.InvalidFramebuffer, analyze(&buf, 48, page, 0));
    try fails(error.Overflow, analyze(&buf, 48, std.math.maxInt(u64), 1));
    put(&buf, 1, 1, .ConventionalMemory);
    try fails(error.InvalidDescriptor, analyze(&buf, 48, 0, 0));
    put(&buf, page, 0, .ConventionalMemory);
    try fails(error.InvalidDescriptor, analyze(&buf, 48, 0, 0));
    put(&buf, page, std.math.maxInt(u64), .ConventionalMemory);
    try fails(error.Overflow, analyze(&buf, 48, 0, 0));
    put(&buf, std.math.maxInt(u64) - (page - 1), 1, .ConventionalMemory);
    try fails(error.Overflow, analyze(&buf, 48, 0, 0));
    put(&buf, page, 2, .ConventionalMemory);
    put(buf[48..], 2 * page, 3, .ReservedMemoryType);
    try fails(error.OverlappingDescriptors, analyze(&buf, 48, 0, 0));
}

const Fake = struct {
    var pool: [32768]u8 align(8) = undefined;
    var live: bool = false;
    var frees: usize = 0;
    var scenario: enum { growth, unstable, read_error, truncated, bad_version, oversized, table } = .growth;
    var table_kind: efi.tables.MemoryType = .ACPIReclaimMemory;
    var read_protected: bool = false;

    fn alloc(kind: efi.tables.MemoryType, n: usize, out: *[*]align(8) u8) callconv(efi.cc) efi.Status {
        if (live or n > pool.len or kind != .LoaderData) return .OutOfResources;
        out.* = &pool;
        live = true;
        return .Success;
    }

    fn free(p: [*]align(8) u8) callconv(efi.cc) efi.Status {
        if (!live or p != &pool) return .InvalidParameter;
        frees += 1;
        live = false;
        return .Success;
    }

    fn read(n: *usize, map: ?[*]Descriptor, _: *usize, stride: *usize, version: *u32) callconv(efi.cc) efi.Status {
        if (map == null) {
            n.* = if (scenario == .oversized) std.math.maxInt(usize) else 48;
            return .BufferTooSmall;
        }
        if (scenario == .unstable or (scenario == .growth and frees == 0)) {
            n.* += 48;
            return .BufferTooSmall;
        }
        if (scenario == .read_error) return .DeviceError;
        stride.* = 48;
        version.* = if (scenario == .bad_version) 2 else 1;
        n.* = if (scenario == .truncated) n.* + 1 else 48;
        if (scenario == .table) {
            put(&pool, page, 1, table_kind);
            map.?[0].attribute.rp = read_protected;
            put(pool[48..], 2 * page, 1, .LoaderData);
            n.* = 96;
        } else put(&pool, page, 17, .ConventionalMemory);
        return .Success;
    }
};

test "GetMemoryMap retries growth and returns every pool even on failure" {
    var bs: efi.tables.BootServices = undefined;
    bs.allocatePool = Fake.alloc;
    bs.freePool = Fake.free;
    bs.getMemoryMap = Fake.read;
    Fake.frees = 0;
    Fake.scenario = .growth;
    const r = try observe(&bs, page, page);
    try eq(Coverage.conventional, r.coverage);
    try eq(17, r.conventional_pages);
    try eq(2, Fake.frees);
    Fake.scenario = .unstable;
    try fails(error.MapUnstable, observe(&bs, 0, 0));
    try eq(6, Fake.frees);
    Fake.scenario = .read_error;
    try fails(error.MapReadFailed, observe(&bs, 0, 0));
    Fake.scenario = .bad_version;
    try fails(error.UnsupportedDescriptorVersion, observe(&bs, 0, 0));
    Fake.scenario = .truncated;
    try fails(error.InvalidMap, observe(&bs, 0, 0));
    Fake.scenario = .oversized;
    try fails(error.MapTooLarge, observe(&bs, 0, 0));
    try eq(9, Fake.frees);
    try std.testing.expect(!Fake.live);
}

test "table window is bounded by the first descriptor and rejects protected or non-data ranges" {
    var bs: efi.tables.BootServices = undefined;
    bs.allocatePool = Fake.alloc;
    bs.freePool = Fake.free;
    bs.getMemoryMap = Fake.read;
    Fake.scenario = .table;
    Fake.read_protected = false;
    for ([_]efi.tables.MemoryType{ .ACPIReclaimMemory, .LoaderData, .RuntimeServicesData, .BootServicesData }) |kind| {
        Fake.table_kind = kind;
        try eq(page - 1, try tableWindow(&bs, page + 1));
        try eq(1, try tableWindow(&bs, 2 * page - 1));
    }
    Fake.read_protected = true;
    try fails(error.UnmappedTable, tableWindow(&bs, page));
    Fake.read_protected = false;
    for ([_]efi.tables.MemoryType{ .ConventionalMemory, .MemoryMappedIO, .LoaderCode, .ReservedMemoryType }) |kind| {
        Fake.table_kind = kind;
        try fails(error.UnmappedTable, tableWindow(&bs, page));
    }
    try fails(error.UnmappedTable, tableWindow(&bs, 0));
    try fails(error.UnmappedTable, tableWindow(&bs, 3 * page));
    try std.testing.expect(!Fake.live);
}

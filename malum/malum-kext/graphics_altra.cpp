// SPDX-License-Identifier: MIT
/* The Astra's desktop without a GPU: a display for WindowServer on the UEFI screen (the BMC's VGA), and an accelerator
 * service that makes Metal load Malum's plug-in, which then draws on the CPU.
 *
 * Both follow Malum's display_bcm2712.cpp and malum_v3d_service.cpp. iomfb_pi5.cpp does the display's protocol. */

#include "iomfb_pi5.hpp"
#include "kext_lock_altra.hpp"
#include "display_altra.hpp"
#include "gl_surfaces_altra.hpp"
#include "windfall_abi.h"
#include "windfall_accel.hpp"
#include "vma2_kpi.hpp"

using namespace malum;

namespace {

constexpr uint32_t kObjectSize = 0x400u; /* larger than IOGPU (0x338), IOUserClient and IOService */
constexpr uint32_t kCommandLineOffset = 0x6Cu; /* in boot_args, as in pack_altra.py */
constexpr uint32_t kVideoOffset = 40u;

struct Video { /* boot_args.Video, filled in by our loader */
    uint64_t base, display, row_bytes, width, height, depth;
};

Video g_video;
uint8_t *g_shadow;         /* what iomfb_pi5 draws */
uint64_t *g_shown;         /* what the screen shows */
volatile uint64_t *g_vram; /* device memory: only aligned stores, and reads are slow */

OSObject *no_alloc(const OSMetaClass *) noexcept {
    return nullptr;
}
void keep(void *) noexcept {}

using altra::KextLock;

bool add_class(CustomMetaClass &meta, const char *name, const OSMetaClass *super) noexcept {
    KextLock lock;
    void *mod = kpi_OSMetaClass_preModLoad("com.apple.driver.FairPlayIOKit");
    const bool ok = meta.init(name, super, kObjectSize, no_alloc);
    if (mod) kpi_OSMetaClass_postModLoad(mod);
    return ok;
}

/* ---------------------------------------------------------------- display */

/* A second screen: the RX 460's scanout surface, once windfall-amdgpu has set a mode (Windfall's MIRROR). */
struct Mirror {
    volatile uint64_t *fb; /* device memory, like g_vram; nullptr: no copy, the card shows its own cursor */
    uint32_t rows, words, pitch_words; /* what both screens share; 8-byte words */
    void (*flush)(void *);
    void *ctx;
    volatile bool cursor_stale; /* with fb nullptr: the card's cursor is not WindowServer's yet */
};
Mirror *volatile g_mirror;
uint64_t *g_mirror_shown; /* what the card shows, at the shadow's layout */

/* Copy the shadow's changed words to one screen, or with all every word; another screen's shown copy is separate,
 * so it can join late. True when something was written. */
bool copy_changed(volatile uint64_t *dst, uint64_t *shown, uint32_t rows, uint32_t words, uint32_t dst_pitch,
                  bool all = false) noexcept {
    bool wrote = false;
    const auto *src = reinterpret_cast<const volatile uint64_t *>(g_shadow);
    const size_t src_pitch = g_video.row_bytes / 8u;
    for (uint32_t y = 0; y < rows; ++y) {
        const size_t s = y * src_pitch;
        const size_t d = static_cast<size_t>(y) * dst_pitch;
        for (uint32_t x = 0; x < words; ++x) {
            const uint64_t v = src[s + x];
            if (v == shown[s + x] && !all) continue;
            shown[s + x] = v;
            dst[d + x] = v;
            wrote = true;
        }
    }
    return wrote;
}

/* Frames the card copied to the host window (Windfall's VGA call). The copy thread reads one at a time, the newest. */
struct CardFrames {
    IOLock *lock;
    display::iomfb::CardFrame next;
    uint64_t next_at, held; /* offsets in the window; held: what the thread draws from, ~0 for nothing */
    uint32_t fence;
    void *ctx;
    bool fresh, reading;
};
CardFrames g_card{};

/* The BMC takes about 6 million writes a second, whether of 8 or 16 bytes and from however many cores
 * (harness/vga-write-test.c): 85 ms for a whole 1080p screen, 1.6 MB in a 60 Hz frame. */
inline void write_pair(volatile uint64_t *at, uint64_t a, uint64_t b) noexcept {
    __asm__ volatile("stp %1, %2, [%0]" ::"r"(at), "r"(a), "r"(b) : "memory");
}

/* For the log every 10 s while the VGA changes */
struct PassTimes {
    uint64_t start, wait, draw, writes;
    uint32_t passes, slowest;
};

/* One VGA update from the card's newest frame; false when there was nothing new. Writing to the VGA over PCIe is slow, so
 * only what changed is written. */
bool draw_card(display::iomfb::CardFrame &f, uint32_t &cursor, PassTimes &t) noexcept {
    static uint32_t *line = static_cast<uint32_t *>(kpi_IOMallocData(g_video.row_bytes)); /* the kext's own data is full */
    if (!line) return false;
    kpi_IOLockLock(g_card.lock);
    const bool fresh = g_card.fresh;
    const uint32_t fence = g_card.fence;
    void *ctx = g_card.ctx;
    if (fresh) f = g_card.next, g_card.held = g_card.next_at;
    if (g_card.held == ~0ULL) f = {};
    g_card.fresh = false;
    g_card.reading = f.va != nullptr;
    kpi_IOLockUnlock(g_card.lock);
    const uint32_t moves = display::iomfb::cursor_changes();
    const bool draw = f.va && (fresh || moves != cursor);
    if (draw) {
        const uint64_t t0 = now_usec();
        if (fresh) (void)windfall::frame_done(ctx, fence, 100000u);
        const uint64_t t1 = now_usec();
        cursor = moves;
        display::iomfb::card_cursor();
        const uint32_t words = static_cast<uint32_t>(g_video.width / 2u);
        const auto *now = reinterpret_cast<const uint64_t *>(line);
        for (uint32_t y = 0; y < g_video.height; ++y) {
            display::iomfb::card_row(line, f, y);
            const size_t at = y * (g_video.row_bytes / 8u);
            uint64_t *shown = g_shown + at;
            uint32_t x = 0;
            for (; x + 2u <= words; x += 2u) {
                if (now[x] == shown[x] && now[x + 1u] == shown[x + 1u]) continue;
                write_pair(g_vram + at + x, shown[x] = now[x], shown[x + 1u] = now[x + 1u]);
                ++t.writes;
            }
            if (x < words && now[x] != shown[x]) g_vram[at + x] = shown[x] = now[x];
        }
        const uint64_t t2 = now_usec();
        t.wait += t1 - t0;
        t.draw += t2 - t1;
        if (t2 - t0 > t.slowest) t.slowest = static_cast<uint32_t>(t2 - t0);
        ++t.passes;
        if (!t.start) t.start = t0;
        if (t2 - t.start >= 10000000u) {
            klog("[ALTRA-GFX] VGA: %u updates in %llu ms; avg wait for the card %llu us, draw %llu us, %llu KiB written; slowest %u us\n",
                 t.passes, (t2 - t.start) / 1000u, t.wait / t.passes, t.draw / t.passes, t.writes / t.passes / 64u, t.slowest);
            t = {};
        }
    }
    kpi_IOLockLock(g_card.lock);
    g_card.reading = false;
    kpi_IOLockUnlock(g_card.lock);
    return draw;
}

void copy_to_screen(void *) noexcept {
    constexpr uint64_t kPassUs = 15000u; /* the VGA shows 60 frames a second; a little less, to not miss one that is early */
    const uint32_t words = static_cast<uint32_t>(g_video.row_bytes / 8u);
    const Mirror *last = nullptr;
    display::iomfb::CardFrame frame{};
    PassTimes times{};
    uint32_t cursor = 0;
    for (;;) {
        const uint64_t start = now_usec();
        if (display::iomfb::card_shows() && (g_card.fresh || frame.va)) {
            const bool drew = draw_card(frame, cursor, times);
            const uint64_t spent = now_usec() - start;
            if (drew && spent < kPassUs) kpi_IOSleep(static_cast<unsigned int>((kPassUs - spent) / 1000u));
            uint64_t now = 0, wait = 0;
            kpi_IOLockLock(g_card.lock);
            if (!g_card.fresh) {
                kpi_clock_get_uptime(&now);
                kpi_nanoseconds_to_absolutetime(8000000u, &wait); /* the cursor moves without a new frame */
                kpi_IOLockSleepDeadline(g_card.lock, &g_card, now + wait, 0u);
            }
            kpi_IOLockUnlock(g_card.lock);
            continue;
        }
        display::iomfb::compose_vga();
        copy_changed(g_vram, g_shown, static_cast<uint32_t>(g_video.height), words, words);
        const Mirror *m = g_mirror;
        /* a new target gets every word once: no fixed 'unlike anything' value exists (~0 is white) */
        if (m && m->fb && copy_changed(m->fb, g_mirror_shown, m->rows, m->words, m->pitch_words, m != last)) m->flush(m->ctx);
        last = m;
        const uint64_t spent = now_usec() - start;
        kpi_IOSleep(spent < kPassUs ? static_cast<unsigned int>((kPassUs - spent) / 1000u) + 1u : 1u);
    }
}

CustomMetaClass g_display_meta;

const OSMetaClass *display_getMetaClass(const void *) noexcept {
    return g_display_meta.as_meta();
}

IOService *make_display_parent() noexcept {
    if (!add_class(g_display_meta, "AltraDisplay", &kpi_gMetaClass_IOService)) return nullptr;
    uint64_t *vptr = clone_vtable(kpi_vtable_IOService, kpi::kVtableSlotsIOService);
    void *mem = kpi_IOMallocData(kObjectSize);
    IOService *resources = kpi_IOService_getResourceService();
    if (!vptr || !mem || !resources) return nullptr;
    set_vslot(vptr, kpi::kSlotDtorD1, keep);
    set_vslot(vptr, kpi::kSlotDtorD0, keep);
    set_vslot(vptr, kpi::kSlotGetMetaClass, display_getMetaClass);
    mem_zero(mem, kObjectSize);
    auto *svc = static_cast<IOService *>(mem);
    kpi_IOService_ctor(svc, g_display_meta.as_meta());
    install_vptr(svc, vptr);
    kpi_OSMetaClass_instanceConstructed(g_display_meta.as_meta());
    if (!kpi_IOService_init(svc, nullptr)) return nullptr;
    kpi_IORegistryEntry_setName(svc, "AltraDisplay", nullptr);
    kpi_IORegistryEntry_setPropStr(svc, "device_type", "display");
    kpi_IORegistryEntry_setPropU64(svc, "AAPL,boot-display", 1u, 32u);
    if (!kpi_IOService_attach(svc, resources)) return nullptr;
    kpi_IOService_start(svc, resources);
    kpi_IOService_registerService(svc, 0u);
    return svc;
}

bool start_display() noexcept {
    g_video = *reinterpret_cast<const Video *>(kpi_PE_boot_args() - kCommandLineOffset + kVideoOffset);
    klog("[ALTRA-GFX] screen %llux%llu, %llu bytes per row, at %#llx\n", g_video.width, g_video.height, g_video.row_bytes,
         g_video.base);
    const size_t size = g_video.row_bytes * g_video.height;
    if (g_video.depth != 32u || g_video.width < 1024u || g_video.width > 4096u || g_video.height < 768u ||
        g_video.height > 2304u || g_video.row_bytes < g_video.width * 4u || g_video.row_bytes % 8u != 0u)
        return false;
    if (kpi_OSKextLoadKextWithIdentifier("com.apple.iokit.IOMobileGraphicsFamily") != 0) return false;
    g_vram = reinterpret_cast<volatile uint64_t *>(kpi_ml_io_map(g_video.base, size));
    g_shadow = static_cast<uint8_t *>(kpi_IOMallocData(size));
    g_shown = static_cast<uint64_t *>(kpi_IOMallocData(size));
    IOService *parent = make_display_parent();
    if (!g_vram || !g_shadow || !g_shown || !parent) return false;
    mem_zero(g_shadow, size);
    for (size_t i = 0; i < size / 8u; ++i)
        g_shown[i] = ~0ULL; /* unlike any frame, so the first copy writes everything */

    display::iomfb::Scanout out{};
    out.pixels = g_shadow;
    out.width = static_cast<uint32_t>(g_video.width);
    out.height = static_cast<uint32_t>(g_video.height);
    out.stride = static_cast<uint32_t>(g_video.row_bytes);
    out.frame_bytes = static_cast<uint32_t>(size);
    out.lock = kpi_IOLockAlloc();
    g_card.lock = kpi_IOLockAlloc();
    g_card.held = ~0ULL;
    if (!g_card.lock) return false;
    out.refresh_mhz = 60000u;
    out.manufacturer = "";
    out.product_name = "Astra VGA";
    {
        KextLock lock;
        if (!display::iomfb::start(parent, out)) return false;
    }
    kpi_IOCreateThread(copy_to_screen, nullptr);
    return true;
}

} // namespace

bool altra::display::mirror(uint64_t phys, uint32_t width, uint32_t height, uint32_t pitch, void (*flush)(void *),
                            void *ctx) noexcept {
    if (!g_shadow) return false;
    if (!phys) {
        /* someone else fills the card's screen (the renderer's scanout): keep only the accelerator, for the cursor */
        auto *off = static_cast<Mirror *>(kpi_IOMallocData(sizeof(Mirror)));
        if (!off) return false;
        mem_zero(off, sizeof(Mirror));
        off->flush = flush;
        off->ctx = ctx;
        off->cursor_stale = true;
        __asm__ volatile("dmb ish" ::: "memory");
        g_mirror = off;
        klog("[ALTRA-GFX] mirror off; the card's cursor follows WindowServer's\n");
        return true;
    }
    windfall::hw_cursor(ctx, nullptr, 0, 0, 0, 0, 0); /* the copy carries the cursor again */
    windfall::flip(ctx, 0u);                           /* and fills the first buffer */
    const size_t size = g_video.row_bytes * g_video.height;
    if (!g_mirror_shown) g_mirror_shown = static_cast<uint64_t *>(kpi_IOMallocData(size));
    auto *m = static_cast<Mirror *>(kpi_IOMallocData(sizeof(Mirror)));
    const uintptr_t va = kpi_ml_io_map(phys, static_cast<size_t>(pitch) * height);
    if (!g_mirror_shown || !m || !va) return false;
    /* The old target and its map stay: the copy thread may still be writing there. A few bytes per call. */
    const uint32_t w = width < g_video.width ? width : static_cast<uint32_t>(g_video.width);
    m->fb = reinterpret_cast<volatile uint64_t *>(va);
    m->rows = height < g_video.height ? height : static_cast<uint32_t>(g_video.height);
    m->words = w / 2u;
    m->pitch_words = pitch / 8u;
    m->flush = flush;
    m->ctx = ctx;
    __asm__ volatile("dmb ish" ::: "memory");
    g_mirror = m;
    klog("[ALTRA-GFX] mirror to %ux%u at %#llx, %u bytes per row\n", w, m->rows, phys, pitch);
    return true;
}

bool altra::display::vga_frame(uint64_t window, uint64_t bytes, uint64_t offset, uint32_t w, uint32_t h, uint32_t pitch,
                               uint32_t fence, void *ctx, uint64_t &held) noexcept {
    static const uint8_t *map; /* the whole window, cached: PCIe snoops. One caller: the renderer */
    held = ~0ULL;
    if (!g_card.lock) return false;
    if (!map) {
        constexpr uint32_t kIOMapCopybackCache = 0x300u;
        IOMemoryDescriptor *md = kpi_IOMemoryDescriptor_withPhysicalAddress(window, bytes, kIODirectionInOut);
        IOMemoryMap *m = md ? kpi_IOMemoryDescriptor_map(md, kIOMapCopybackCache) : nullptr;
        map = m ? reinterpret_cast<const uint8_t *>(kpi_IOMemoryMap_getVirtualAddress(m)) : nullptr;
        klog("[ALTRA-GFX] VGA frames from the card: host window %#llx+%#llx %s\n", window, bytes, map ? "mapped" : "NOT mapped");
        if (!map) return false;
    }
    kpi_IOLockLock(g_card.lock);
    if (w) {
        g_card.next = {map + offset, w, h, pitch};
        g_card.next_at = offset;
        g_card.fence = fence;
        g_card.ctx = ctx;
        g_card.fresh = true;
        ::malum::display::iomfb::card_frames(true);
        held = g_card.held;
        kpi_IOLockWakeup(g_card.lock, &g_card, true);
    } else {
        ::malum::display::iomfb::card_frames(false);
        g_card.fresh = false;
        g_card.held = ~0ULL;
        while (g_card.reading) {
            kpi_IOLockUnlock(g_card.lock);
            kpi_IOSleep(1u);
            kpi_IOLockLock(g_card.lock);
        }
    }
    kpi_IOLockUnlock(g_card.lock);
    return true;
}

void altra::display::cursor(const uint8_t *px, uint32_t stride, uint32_t w, uint32_t h, int32_t x, int32_t y) noexcept {
    Mirror *m = g_mirror;
    if (!m || m->fb) return;
    windfall::hw_cursor(m->ctx, px, stride, w, h, x, y);
    m->cursor_stale = false;
}

void altra::display::flip(uint32_t slot) noexcept {
    const Mirror *m = g_mirror;
    if (m && !m->fb) windfall::flip(m->ctx, slot);
}

namespace {
display::iomfb::Mode *mode_list(const wf_display &d) noexcept {
    static display::iomfb::Mode list[WF_DISPLAY_MAX_MODES]; /* one caller: the program that has the card's monitors */
    for (uint32_t i = 0; i < d.count; ++i) {
        const wf_mode &m = d.modes[i];
        list[i] = {m.clock,
                   m.hdisplay, uint32_t(m.hsync_start - m.hdisplay), uint32_t(m.hsync_end - m.hsync_start), uint32_t(m.htotal - m.hsync_end),
                   m.vdisplay, uint32_t(m.vsync_start - m.vdisplay), uint32_t(m.vsync_end - m.vsync_start), uint32_t(m.vtotal - m.vsync_end),
                   !(m.negative & 1u), !(m.negative & 2u)};
    }
    return list;
}
} // namespace

void altra::display::modes(const wf_display &d) noexcept { ::malum::display::iomfb::set_modes(d.edid, mode_list(d), d.count); }

uint32_t altra::display::displays() noexcept { return ::malum::display::iomfb::displays(); }
bool altra::display::pointer_memory(uint64_t phys, uint64_t bytes) noexcept { return ::malum::display::iomfb::pointer_memory(phys, bytes); }
bool altra::display::view(uint32_t display, View &v) noexcept { return ::malum::display::iomfb::view(display, v); }
bool altra::display::off(uint32_t display) noexcept { return ::malum::display::iomfb::turned_off(display); }
void altra::display::monitor(uint32_t display, const wf_display *d) noexcept {
    ::malum::display::iomfb::set_monitor(display, d ? d->edid : nullptr, d ? mode_list(*d) : nullptr, d ? d->count : 0u);
}

uint32_t altra::display::wanted(uint32_t &index, uint32_t &w, uint32_t &h) noexcept {
    return ::malum::display::iomfb::wanted_mode(index, w, h);
}

/* The pipe starts without a cursor in its new mode. */
void altra::display::shown() noexcept {
    Mirror *m = g_mirror;
    if (m && !m->fb) m->cursor_stale = true;
}

bool altra::display::cursor_stale() noexcept {
    const Mirror *m = g_mirror;
    return m && !m->fb && m->cursor_stale;
}

namespace {

/* ------------------------------------------------------------ accelerator */

CustomMetaClass g_client_meta, g_accel_meta;
uint64_t *g_client_vptr;

const OSMetaClass *client_getMetaClass(const void *) noexcept {
    return g_client_meta.as_meta();
}
const OSMetaClass *accel_getMetaClass(const void *) noexcept {
    return g_accel_meta.as_meta();
}

IOReturn client_close(void *self) noexcept {
    kpi_IOService_terminate(static_cast<IOService *>(self), 0u);
    return kIOReturnSuccess;
}

/* The plug-in asks for GPU memory and jobs here, and draws on the CPU when that fails. */
IOReturn client_method(void *, uint32_t, IOExternalMethodArguments *, IOExternalMethodDispatch *, OSObject *,
                       void *) noexcept {
    return kIOReturnUnsupported;
}

IOReturn accel_newUserClient5(void *self, task_t task, void *security, uint32_t type, OSDictionary *props,
                              IOUserClient **handler) noexcept {
    if (!handler) return kIOReturnBadArgument;
    IOReturn result;
    if (altra::gl::open(static_cast<IOService *>(self), task, security, type, handler, &result)) return result;
    void *mem = kpi_IOMallocData(kObjectSize);
    if (!mem) return kIOReturnNoMemory;
    mem_zero(mem, kObjectSize);
    kpi_IOUserClient_ctor(mem, g_client_meta.as_meta());
    install_vptr(mem, g_client_vptr);
    kpi_OSMetaClass_instanceConstructed(g_client_meta.as_meta());
    auto *svc = static_cast<IOService *>(mem);
    if (!kpi_IOUserClient_initWithTask4(mem, task, security, type, props) ||
        !kpi_IOService_attach(svc, static_cast<IOService *>(self)) ||
        !kpi_IOService_start(svc, static_cast<IOService *>(self))) {
        kpi_OSObject_release(reinterpret_cast<const OSObject *>(mem));
        return kIOReturnError;
    }
    *handler = static_cast<IOUserClient *>(mem);
    return kIOReturnSuccess;
}

IOReturn accel_newUserClient4(void *self, task_t task, void *security, uint32_t type, IOUserClient **handler) noexcept {
    return accel_newUserClient5(self, task, security, type, nullptr, handler);
}

using Destructor = void (*)(void *);
Destructor g_client_destroy;

void client_delete(void *self) noexcept {
    g_client_destroy(self);
    kpi_IOFreeData(self, kObjectSize);
}

bool start_accelerator() noexcept {
    if (kpi_OSKextLoadKextWithIdentifier("com.apple.iokit.IOGPUFamily") != 0) return false;
    if (!add_class(g_client_meta, "AltraAcceleratorUserClient", &kpi_gMetaClass_IOUserClient) ||
        !add_class(g_accel_meta, "AltraAccelerator", &kpi_gMetaClass_IOGPU))
        return false;
    g_client_vptr = clone_vtable(kpi_vtable_IOUserClient, kpi::kVtableSlotsIOUserClient);
    uint64_t *vptr = clone_vtable(kpi_vtable_IOGPU, kpi::kVtableSlotsIOGPU);
    void *mem = kpi_IOMallocData(kObjectSize);
    IOService *resources = kpi_IOService_getResourceService();
    if (!g_client_vptr || !vptr || !mem || !resources) return false;
    g_client_destroy = reinterpret_cast<Destructor>(g_client_vptr[kpi::kSlotDtorD1]);
    set_vslot(g_client_vptr, kpi::kSlotDtorD0, client_delete);
    set_vslot(g_client_vptr, kpi::kSlotGetMetaClass, client_getMetaClass);
    set_vslot(g_client_vptr, kpi::kSlotUCClientClose, client_close);
    set_vslot(g_client_vptr, kpi::kSlotUCExternalMethod, client_method);
    set_vslot(vptr, kpi::kSlotDtorD1, keep);
    set_vslot(vptr, kpi::kSlotDtorD0, keep);
    set_vslot(vptr, kpi::kSlotGetMetaClass, accel_getMetaClass);
    set_vslot(vptr, kpi::kSlotNewUserClient5, accel_newUserClient5);
    set_vslot(vptr, kpi::kSlotNewUserClient4, accel_newUserClient4);

    mem_zero(mem, kObjectSize);
    auto *svc = static_cast<IOService *>(mem);
    kpi_IOGPU_ctor(svc, g_accel_meta.as_meta());
    install_vptr(svc, vptr);
    kpi_OSMetaClass_instanceConstructed(g_accel_meta.as_meta());
    if (!kpi_IOService_init(svc, nullptr)) return false;
    kpi_IORegistryEntry_setName(svc, "AltraAccelerator", nullptr);
    kpi_IORegistryEntry_setPropStr(svc, "IOClass", "AltraAccelerator");
    kpi_IORegistryEntry_setPropStr(svc, "IOMatchCategory", "IOAccelerator");
    kpi_IORegistryEntry_setPropStr(svc, "IOUserClientClass", "AltraAcceleratorUserClient");
    kpi_IORegistryEntry_setPropStr(svc, "MetalPluginName", "RavynV3DMetal");
    kpi_IORegistryEntry_setPropStr(svc, "MetalPluginClassName", "RavynV3DMTLDevice");
    // Without IOGLBundleName OpenGL uses GLRendererFloat, on the CPU. AppleMetalOpenGLRenderer aborts ("Unknown GPU!!")
    // with an older plug-in, so pack_altra.py only sets the boot argument for a payload that trusts one that can.
    if (altra::gl::enable(svc, vptr)) kpi_IORegistryEntry_setPropStr(svc, "IOGLBundleName", "AppleMetalOpenGLRenderer");
    kpi_IORegistryEntry_setPropStr(svc, "IOGLESBundleName", "AppleMetalGLRenderer");
    kpi_IORegistryEntry_setPropStr(svc, "model", "Software rendering on Ampere Altra");
    kpi_IORegistryEntry_setPropU64(svc, "IOAccelRevision", 2u, 32u);
    kpi_IORegistryEntry_setPropU64(svc, "IOAcceleratorTypes", 1u, 32u);
    kpi_IORegistryEntry_setPropU64(svc, "GPUCoreCount", 1u, 32u);
    if (!kpi_IOService_attach(svc, resources)) return false;
    kpi_IOService_start(svc, resources);
    kpi_IOService_registerService(svc, 0u);
    return true;
}

} // namespace

void altra_start_graphics() noexcept {
    const bool display = start_display();
    const bool accelerator = display && start_accelerator();
    klog("[ALTRA-GFX] display %s, accelerator %s\n", display ? "ok" : "not started", accelerator ? "ok" : "not started");
}

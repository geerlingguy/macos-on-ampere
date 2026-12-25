// SPDX-License-Identifier: MIT
#pragma once

/* OpenGL windows: IOGPUFamily's own user clients for window surfaces (0x20, WindowServer) and OpenGL drawables (7, the
 * app's Metal plug-in), on our accelerator. We never run IOGPU::start, so the few fields of IOGPU the two classes read
 * are filled in here. Their offsets were read from the disassembly of one kernel, and no other gets the feature. */

#include "malum_platform.hpp"
#include "vma2_kpi.hpp"

namespace altra::gl {

using namespace malum;

constexpr uint32_t kDrawable = 7u, kSurface = 0x20u; /* user client types */
constexpr uint32_t kSurfaceSlots = 311u, kDrawableSlots = 316u;
constexpr uint32_t kSurfaceSignalEvent = 18u, kDrawableSignalEvent = 4u; /* external methods */

/* Offsets in IOGPU */
constexpr uint32_t kSurfaceRoot = 248u, kDrawables = 488u, kSurfaces = 512u, kSurfaceLock = 544u, kMaxSize = 608u;
constexpr uint32_t kDrawablesLock = kDrawables + 16u, kSurfacesLock = kSurfaces + 24u;
constexpr uint16_t kMaxTexture = 16384u;

inline IOService *g_accel; /* set: the feature is on */
inline IOLock *g_lock;
inline uint64_t *g_vptr[2]; /* surface, drawable */

template <typename T> T &field(uint32_t offset) noexcept {
    return *reinterpret_cast<T *>(reinterpret_cast<uint8_t *>(g_accel) + offset);
}

inline bool same_kernel() noexcept {
    static constexpr char want[] = "root:xnu-13432.41.4~25/RELEASE_ARM64_VMAPPLE";
    bool found = false;
    for (const char *p = kpi_version; *p && !found; ++p) {
        uint32_t i = 0;
        while (want[i] && p[i] == want[i]) ++i;
        found = !want[i];
    }
    /* The instructions that use each offset */
    const struct {
        void (*fn)(void);
        uint32_t at, word;
    } uses[] = {
        {kpi_IOGPU_surfaceLock, 0x4u, 0xf9411000u},                    /* ldr x0, [x0, #544] */
        {kpi_IOGPUSurfaceMTL_surfaceStart, 0xb0u, 0x91080100u},        /* add x0, x8, #512 */
        {kpi_IOGPUGLDrawable_start, 0x6cu, 0x9107a100u},               /* add x0, x8, #488 */
        {kpi_IOGPUSurfaceMTL_isSurfaceSizeSupported, 0x8u, 0x7944c109u},  /* ldrh w9, [x8, #608] */
        {kpi_IOGPUSurfaceMTL_isSurfaceSizeSupported, 0x1cu, 0x7944c508u}, /* ldrh w8, [x8, #610] */
        {kpi_IOGPUGLDrawable_create_mach_port, 0x50u, 0xf9407d00u},    /* ldr x0, [x8, #248] */
    };
    for (const auto &u : uses)
        found = found && *reinterpret_cast<const uint32_t *>(reinterpret_cast<uintptr_t>(u.fn) + u.at) == u.word;
    return found;
}

/* Signaling a shared event reaches the accelerator's event and fence machines, which only IOGPU::start makes: any
 * process could panic the kernel. Metal and WindowServer don't need it for this. */
using ExternalMethod = IOReturn (*)(void *, uint32_t, IOExternalMethodArguments *, IOExternalMethodDispatch *,
                                    OSObject *, void *);
template <uint32_t I, uint32_t Refused>
IOReturn method(void *self, uint32_t selector, IOExternalMethodArguments *args, IOExternalMethodDispatch *dispatch,
                OSObject *target, void *reference) noexcept {
    if (selector == Refused) return kIOReturnUnsupported;
    const uint64_t *apple = (I ? kpi_vtable_IOGPUGLDrawable : kpi_vtable_IOGPUSurfaceMTL) + 2;
    return reinterpret_cast<ExternalMethod>(apple[kpi::kSlotUCExternalMethod])(self, selector, args, dispatch, target,
                                                                               reference);
}

/* isIdle reads the event machine too, for a surface's state. Nothing runs through IOGPU here. */
inline bool idle(void *) noexcept {
    return true;
}

/* Call before the accelerator is attached. False: no OpenGL windows, and nothing was changed. */
inline bool enable(IOService *accel, uint64_t *vptr) noexcept {
    int on = 0;
    if (!kpi_PE_parse_boot_argn("malum_opengl", &on, sizeof on) || on != 1) return false;
    if (!same_kernel()) {
        klog("[ALTRA-GFX] no OpenGL windows: not the kernel this was read from\n");
        return false;
    }
    g_accel = accel;
    bool untouched = !field<uint64_t>(kSurfaceRoot) && !field<uint64_t>(kSurfaceLock) && !field<uint32_t>(kMaxSize);
    for (uint32_t at = kDrawables; at < kSurfaceLock; at += 8u) untouched = untouched && !field<uint64_t>(at);
    uint32_t slot = 0;
    while (slot < kpi::kVtableSlotsIOGPU && vptr[slot] != reinterpret_cast<uint64_t>(kpi_IOGPU_isIdle)) ++slot;
    g_lock = kpi_IOLockAlloc();
    IOLock *surface_lock = kpi_IOLockAlloc();
    g_vptr[0] = clone_vtable(kpi_vtable_IOGPUSurfaceMTL, kSurfaceSlots);
    g_vptr[1] = clone_vtable(kpi_vtable_IOGPUGLDrawable, kDrawableSlots);
    if (!untouched || slot == kpi::kVtableSlotsIOGPU || !g_lock || !surface_lock || !g_vptr[0] || !g_vptr[1]) {
        klog("[ALTRA-GFX] no OpenGL windows: fields untouched %d, isIdle's slot %u\n", untouched, slot);
        g_accel = nullptr; /* what was allocated stays, once per boot */
        return false;
    }
    set_vslot(g_vptr[0], kpi::kSlotUCExternalMethod, method<0u, kSurfaceSignalEvent>);
    set_vslot(g_vptr[1], kpi::kSlotUCExternalMethod, method<1u, kDrawableSignalEvent>);
    set_vslot(vptr, slot, idle);
    kpi_IOGPUGLDrawableList_init(&field<uint8_t>(kDrawables));
    kpi_IOGPUSurfaceMTLList_init(&field<uint8_t>(kSurfaces));
    field<IOLock *>(kSurfaceLock) = surface_lock;
    field<uint16_t>(kMaxSize) = field<uint16_t>(kMaxSize + 2u) = kMaxTexture;
    if (!field<uint64_t>(kDrawablesLock) || !field<uint64_t>(kSurfacesLock)) {
        klog("[ALTRA-GFX] no OpenGL windows: no memory for the lists\n");
        g_accel = nullptr;
        return false;
    }
    klog("[ALTRA-GFX] OpenGL windows on (boot-arg malum_opengl)\n");
    return true;
}

/* True when `type` is ours to answer; *result then says how it went. */
inline bool open(IOService *accel, task_t task, void *security, uint32_t type, IOUserClient **handler,
                 IOReturn *result) noexcept {
    if (!g_accel || accel != g_accel || (type != kDrawable && type != kSurface)) return false;
    *result = kIOReturnUnsupported;
    kpi_IOLockLock(g_lock);
    if (!field<IOService *>(kSurfaceRoot)) { /* it may start after us; the reference is kept */
        OSDictionary *match = kpi_IOService_serviceMatching("IOSurfaceRoot", nullptr);
        if (match) {
            field<IOService *>(kSurfaceRoot) = kpi_IOService_copyMatchingService(match);
            kpi_OSObject_release(reinterpret_cast<const OSObject *>(match));
        }
    }
    const bool root = field<IOService *>(kSurfaceRoot) != nullptr;
    kpi_IOLockUnlock(g_lock);
    if (!root) return true;
    *result = kpi_IOGPU_newUserClient(accel, task, security, type, handler);
    /* No caller has the client yet, so its vtable can still change. */
    if (*result == kIOReturnSuccess && *handler) install_vptr(*handler, g_vptr[type == kDrawable]);
    return true;
}

} // namespace altra::gl

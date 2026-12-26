// SPDX-License-Identifier: MIT
/* What programs read to identify the machine.
 * kern.hv_vmm_present: see malum_hv_vmm_present_hook below.
 * The rest is set so that Geekbench Browser keeps its results.
 * Same idea as Project Malum b576465 for the Pi 5, written for the Astra:
 *   - /chosen effective-production-status-ap = 1. The vmapple device tree says 0, a dev-fused prototype, and
 *     Geekbench Browser drops results from those (it answers {"id":0}). Boot-arg malum_devfused=1 keeps 0.
 *   - en0 gets IOPrimaryInterface = true. Apps find the machine's MAC address by matching that property; Geekbench
 *     hashes it into its system_uuid. en0 here is Apple's driver for the BMC's USB network adapter, which says No. */

#include "vma2_kpi.hpp"

using namespace malum;

namespace {

OSObject *obj(void *p) { return reinterpret_cast<OSObject *>(p); }

void publish_production_status() {
    int devfused = 0;
    if (kpi_PE_parse_boot_argn("malum_devfused", &devfused, sizeof(devfused)) && devfused == 1) {
        klog("[ALTRA-SYSINFO] malum_devfused=1: effective-production-status-ap left as booted\n");
        return;
    }
    OSObject *chosen =
        reinterpret_cast<OSObject *>(kpi_IORegistryEntry_fromPath("IODeviceTree:/chosen", nullptr, nullptr, nullptr, nullptr));
    const uint32_t production = 1u;
    OSData *value = kpi_OSData_withBytes(&production, sizeof(production));
    const bool ok = chosen && value && kpi_IORegistryEntry_setPropObj(chosen, "effective-production-status-ap", obj(value));
    if (value) kpi_OSObject_release(obj(value));
    if (chosen) kpi_OSObject_release(chosen);
    klog("[ALTRA-SYSINFO] effective-production-status-ap=1: %d\n", ok);
}

/* en0 appears once Apple's USB stack has found the adapter, well after this kext starts. */
void mark_en0_primary(void *) {
    for (int i = 0; i < 600; ++i, kpi_IOSleep(1000u)) {
        OSDictionary *match = kpi_IOService_serviceMatching("IOEthernetInterface", nullptr);
        OSObject *props = kpi_OSDictionary_withCapacity(1u);
        OSObject *name = kpi_OSString_withCString("en0");
        IOService *en0 = nullptr;
        if (match && props && name && kpi_OSDictionary_setObject(props, "BSD Name", name) &&
            kpi_OSDictionary_setObject(obj(match), "IOPropertyMatch", props))
            en0 = kpi_IOService_copyMatchingService(match);
        if (name) kpi_OSObject_release(name);
        if (props) kpi_OSObject_release(props);
        if (match) kpi_OSObject_release(obj(match));
        if (!en0) continue;
        const bool ok = kpi_IORegistryEntry_setPropBool(en0, "IOPrimaryInterface", true);
        kpi_OSObject_release(obj(en0));
        klog("[ALTRA-SYSINFO] en0 IOPrimaryInterface after %d s: %d\n", i, ok);
        return;
    }
    klog("[ALTRA-SYSINFO] no en0 after 600 s\n");
}

bool g_hide_vm = false; /* set before the first process starts; false is Apple's own answer */

bool str_eq(const char *a, const char *b) {
    for (; *a && *a == *b; ++a, ++b) {}
    return *a == *b;
}

/* Programs that still read 1:
 *   - kernel_task, so that the kernel's own view doesn't change
 *   - watchdogd, which takes a missing watchdog driver only in a VM, and panics macOS if it keeps crashing
 *   - WindowServer, where QuartzCore would pick a 10-bit screen format and shared events, which Windfall lacks
 *   - bluetoothd, which looks for a Bluetooth chip and quits every 10 s
 *   - PerfPowerServices, which reads the keys of an SMC that isn't there and keeps a core busy
 *   - com.apple.WebKit.GPU, which crashes about a second after Safari shows any page
 *   - mediaanalysisd and visualintelligenced: MPS picks convolutions with 64 textures, Windfall has 16 slots */
bool sees_vm(const char *process) {
    static const char *const names[] = {"kernel_task", "watchdogd", "WindowServer", "bluetoothd", "PerfPowerServices",
                                       "com.apple.WebKit.GPU", "mediaanalysisd", "visualintelligenced"};
    for (const char *name : names)
        if (str_eq(process, name)) return true;
    return false;
}

} // namespace

/* Replaces the handler of kern.hv_vmm_present (build_malum_kext.py). Apple's device tree for virtual Macs says 1, but
 * nothing virtual is under macOS here, and some of Apple's code refuses to work in a VM (WebGPU, VFX). The device tree
 * keeps its 1 for the kernel. Boot-arg malum_vm=1 gives every program 1 again. */
extern "C" int malum_hv_vmm_present_hook(void *oidp, void *, int, void *req) {
    char process[32] = {};
    kpi_proc_selfname(process, static_cast<int>(sizeof(process)));
    uint32_t booted = 0u;
    (void)kpi_PE_get_default("vmm-present", &booted, sizeof(booted));
    int present = booted != 0u && (!g_hide_vm || sees_vm(process));
    return kpi_sysctl_handle_int(oidp, &present, 0, req);
}

void altra_publish_sysinfo() noexcept {
    int vm = 0;
    g_hide_vm = !(kpi_PE_parse_boot_argn("malum_vm", &vm, sizeof(vm)) && vm == 1);
    klog("[ALTRA-SYSINFO] kern.hv_vmm_present: %s\n", g_hide_vm ? "0, but 1 for watchdogd, WindowServer and a few more" : "as booted");
    publish_production_status();
    kpi_IOCreateThread(mark_en0_primary, nullptr);
}

// SPDX-License-Identifier: MIT
/* Lists the machine's PCIe GPU (an RX 460 on the Astra) on Apple's emulated PCI bridge, so IOPCIFamily makes a nub
 * for it and ioreg and System Information show it.
 *
 * macOS sees a copy of the GPU's config space, taken once from ECAM, never the card: no write reaches the device.
 * The copy hides what IOPCIFamily would act on before there is a driver: the BARs and ROM (the bridge has one
 * window, the USB controller's, and its configurator may move BARs inside it), the interrupt pin, power management
 * (IOPCIFamily would wait for a D0 that no write can bring), MSI and MSI-X, the extended capabilities, and the other
 * functions. Windfall gets the second one, the HD Audio controller for HDMI and DisplayPort, without a nub for it.
 *
 * Once the nub exists, Windfall's accelerator (windfall/kernel/windfall_accel.cpp) gets the card: this file then writes its config space
 * to turn on memory decode, to read the option ROM and to let the card reach the DMA window. The boot
 * argument altra_gpu=0 leaves the card alone. */

#include "gpu_pci_altra.hpp"
#include "altra_machine.hpp"
#include "windfall_accel.hpp"
#include "display_altra.hpp"
#include "vma2_kpi.hpp"

using namespace malum;

namespace {

constexpr uint32_t kCapPm = 0x01u, kCapMsi = 0x05u, kCapMsix = 0x11u;
uint32_t g_cfg[64];  /* 0x00-0xFF, as macOS sees it */
uint32_t g_real[64]; /* the card's own, at boot */
MmioRegion g_ecam;
MmioRegion g_sound; /* the HD Audio function's config space */
int g_state;        /* 0 not yet, 1 listed, -1 none */

uint8_t byte_at(uint32_t off) { return static_cast<uint8_t>(g_cfg[off / 4u] >> (8u * (off & 3u))); }

void set_byte(uint32_t off, uint8_t v) {
    const uint32_t shift = 8u * (off & 3u);
    g_cfg[off / 4u] = (g_cfg[off / 4u] & ~(0xFFu << shift)) | static_cast<uint32_t>(v) << shift;
}

/* Unlinks power management, MSI and MSI-X from the capability list; at most 48 entries fit in 0x40-0xFF. */
void hide_caps() {
    uint32_t link = 0x34u;
    for (int i = 0; i < 48; ++i) {
        const uint8_t cap = byte_at(link) & 0xFCu;
        if (cap < 0x40u) return;
        const uint8_t id = byte_at(cap);
        klog("[ALTRA-GPU] capability %#x at %#x, next dword %#x\n", id, cap, g_cfg[cap / 4u + 1u]); /* PM: PMCSR */
        if (id == kCapPm || id == kCapMsi || id == kCapMsix)
            set_byte(link, byte_at(cap + 1u)); /* the previous entry skips this one */
        else
            link = cap + 1u;
    }
}

/* A capability in a function's config space, or 0. */
uint32_t capability(const MmioRegion &cfg, uint32_t id) {
    uint32_t cap = cfg.rd16(0x34u) & 0xFCu;
    for (int i = 0; i < 48 && cap >= 0x40u; ++i) {
        const uint16_t head = cfg.rd16(cap);
        if ((head & 0xFFu) == id) return cap;
        cap = (head >> 8) & 0xFCu;
    }
    return 0;
}

/* The memory BAR (0-5) at bus address pa, or -1. */
int bar_at(uint64_t pa) {
    for (int i = 0; i < 6; ++i) {
        const uint32_t lo = g_real[4 + i];
        if (lo & 1u) continue; /* I/O */
        const bool wide = (lo & 6u) == 4u;
        const uint64_t at = (lo & ~0xFull) | (wide && i < 5 ? static_cast<uint64_t>(g_real[5 + i]) << 32 : 0u);
        if (at == pa) return i;
        if (wide) ++i;
    }
    return -1;
}

/* Lets the card reach host memory. No Snoop off: Polaris's VMID 0 has no snooped PTEs, and No-Snoop reads of the
 * window miss what the CPU's caches hold (suspected from boot 35: descriptors in host RAM read stale). */
void start_dma(const MmioRegion &cfg) {
    cfg.wr16(4u, static_cast<uint16_t>(cfg.rd16(4u) | 4u)); /* bus master */
    if (const uint32_t pcie = capability(cfg, 0x10u)) {
        const uint16_t devctl = cfg.rd16(pcie + 8u);
        cfg.wr16(pcie + 8u, static_cast<uint16_t>(devctl & ~(1u << 11)));
        klog("[ALTRA-GPU] bus mastering on, PCIe DevCtl %#x -> %#x\n", devctl, cfg.rd16(pcie + 8u));
    }
}
void start_dma() { start_dma(g_ecam); }

/* Turns on the HD Audio function, which reads its samples from the DMA window, without interrupts. Returns the address of
 * its registers, or 0 if the card has none with an address. */
uint64_t start_sound() {
    if (!g_sound.valid() || (g_sound.rd32(0u) & 0xFFFFu) != (g_real[0] & 0xFFFFu) || g_sound.rd32(8u) >> 16 != 0x0403u) return 0;
    const uint32_t lo = g_sound.rd32(0x10u);
    const uint64_t regs = (lo & ~0xFull) | ((lo & 6u) == 4u ? static_cast<uint64_t>(g_sound.rd32(0x14u)) << 32 : 0u);
    if ((lo & 1u) || !regs || (regs & 0x3FFFu)) {
        klog("[ALTRA-GPU] sound: no address (BAR0 %#x)\n", lo);
        return 0;
    }
    if (const uint32_t pm = capability(g_sound, kCapPm); pm && (g_sound.rd16(pm + 4u) & 3u)) {
        g_sound.wr16(pm + 4u, static_cast<uint16_t>(g_sound.rd16(pm + 4u) & ~3u)); /* D0 */
        kpi_IOSleep(20u); /* Nvidia's needs more than the 10 ms of the PCI specification (Linux: quirk_nvidia_hda_pm) */
    }
    g_sound.wr16(4u, static_cast<uint16_t>(g_sound.rd16(4u) | 0x402u)); /* memory decode, no interrupt line */
    start_dma(g_sound);
    klog("[ALTRA-GPU] sound: id %#x, registers %#llx, command %#x\n", g_sound.rd32(0u), static_cast<unsigned long long>(regs),
         g_sound.rd16(4u));
    return regs;
}

/* Hands the card to pectin's accelerator, with the BARs machines/NAME.conf has from Linux's sysfs (CPU addresses).
 * They must equal the card's BARs (bus addresses): nothing here knows another translation. */
void start_driver(IOService *nub) {
    uint32_t on = 1;
    kpi_PE_parse_boot_argn("altra_gpu", &on, sizeof on);
    if (!on) {
        klog("[ALTRA-GPU] altra_gpu=0: no driver\n");
        return;
    }
    uint64_t vram = 0, vramSize = 0, regs = 0, regsSize = 0, rom = 0, romSize = 0;
    if (!machine::number("malum-gpu-vram", &vram) || !machine::number("malum-gpu-vram-size", &vramSize) ||
        !machine::number("malum-gpu-regs", &regs) || !machine::number("malum-gpu-regs-size", &regsSize) ||
        !machine::number("malum-gpu-rom", &rom) || !machine::number("malum-gpu-rom-size", &romSize)) {
        klog("[ALTRA-GPU] no BARs in the machine config: no driver\n");
        return;
    }
    const bool nvidia = (g_real[0] & 0xFFFFu) == 0x10DEu; /* no driver yet: windfall-nvidia starts it by hand */
    const bool intel = (g_real[0] & 0xFFFFu) == 0x8086u;  /* and windfall-intel this one */
    const bool amd = !nvidia && !intel;
    if (intel) rom = romSize = 0; /* nothing reads it */
    /* Workstation Blackwell cards have 64 MiB of registers; everything Windfall uses is in the first 16 */
    if (!amd && regsSize > 16u << 20) regsSize = 16u << 20;
    const int vramBar = bar_at(vram), regsBar = bar_at(regs);
    if (vramBar < 0 || regsBar < 0 || (!intel && (g_real[12] & ~0x7FFu) != rom) || romSize > (1u << 20) ||
        (amd && regsSize > 1u << 20)) {
        klog("[ALTRA-GPU] BARs %#llx/%#llx/%#llx not at the config's addresses: no driver\n",
             static_cast<unsigned long long>(vram), static_cast<unsigned long long>(regs),
             static_cast<unsigned long long>(rom));
        return;
    }
    if (!amd) g_ecam.wr16(4u, static_cast<uint16_t>(g_ecam.rd16(4u) | 0x400u)); /* nothing takes its interrupt line */
    const uint16_t cmd = g_ecam.rd16(4u);
    /* Navi 14 (Radeon Pro W5500), Navi 22 (RX 6700 XT), Navi 32 (Radeon PRO W7700) and Navi 48 (RX 9070 XT): UEFI starts the card and leaves
     * bus mastering on (m17-1). Off until Windfall's page table is in place (start_dma at HANDOFF). */
    const uint32_t id = g_real[0] >> 16;
    const bool navi = id == 0x7341u || id == 0x73DFu || id == 0x7470u || id == 0x7550u;
    g_ecam.wr16(4u, static_cast<uint16_t>((navi ? cmd & ~4u : cmd) | 2u)); /* memory decode */
    MmioRegion mmio{};
    const bool regsMapped = amd && mmio.map(regs, 0x8000u);
    /* CONFIG_MEMSIZE (dword 0x150a; Navi, nbio_2_3_offset.h: 0xd20 + 0xc3): 0 before the card is posted, all ones if
     * the registers don't answer. AMD only */
    const uint32_t memsizeReg = (navi ? 0xDE3u : 0x150Au) * 4u;
    const uint32_t memsize = regsMapped ? mmio.rd32(memsizeReg) : ~0u;
    /* Host memory for the GPU: the loader checked the window is free RAM, and its bus addresses are its physical
     * ones only while the segment's SMMU lets DMA through untranslated, as the USB driver checks too. */
    uint64_t smmuPa = 0, dma = 0, dmaSize = 0;
    if (machine::number("malum-gpu-smmu", &smmuPa) && machine::number("malum-gpu-dma", &dma) &&
        machine::number("malum-gpu-dma-size", &dmaSize)) {
        MmioRegion smmu{};
        const bool mapped = smmu.map(smmuPa, 0x1000u);
        const uint32_t cr0 = mapped ? smmu.rd32(0x20u) : ~0u, gbpa = mapped ? smmu.rd32(0x44u) : ~0u;
        klog("[ALTRA-GPU] SMMU CR0 %#x GBPA %#x, DMA window %#llx+%#llx\n", cr0, gbpa,
             static_cast<unsigned long long>(dma), static_cast<unsigned long long>(dmaSize));
        if ((cr0 & 1u) != 0u || (gbpa & (1u << 20)) != 0u) dma = dmaSize = 0; /* translated or blocked */
        else if (!navi) start_dma();
    }
    decltype(kpi_IOBufferMemoryDescriptor_withOptions(kIODirectionInOut, romSize, 4096u)) buf = nullptr;
    uint32_t signature = 0;
    if (!intel) {
        buf = kpi_IOBufferMemoryDescriptor_withOptions(kIODirectionInOut, romSize, 4096u);
        auto *copy = buf ? static_cast<uint32_t *>(kpi_IOBufferMemoryDescriptor_getBytesNoCopy(buf)) : nullptr;
        MmioRegion r{};
        if (!copy || !r.map(rom, romSize)) {
            klog("[ALTRA-GPU] could not map the option ROM: no driver\n");
            return;
        }
        g_ecam.wr32(0x30u, g_real[12] | 1u); /* ROM decode, only while copying */
        for (uint32_t i = 0; i < romSize / 4u; ++i)
            copy[i] = r.rd32(4u * i);
        g_ecam.wr32(0x30u, g_real[12]);
        signature = copy[0] & 0xFFFFu;
    }
    klog("[ALTRA-GPU] CONFIG_MEMSIZE %#x after decode on, %#x after the ROM copy; command now %#x\n", memsize,
         regsMapped ? mmio.rd32(memsizeReg) : ~0u, g_ecam.rd16(4u));
    klog("[ALTRA-GPU] command %#x, VRAM BAR%d %#llx+%#llx, registers BAR%d, ROM signature %#x\n", cmd, vramBar,
         static_cast<unsigned long long>(vram), static_cast<unsigned long long>(vramSize), regsBar, signature);
    if (!intel && signature != 0xAA55u) return;
    const uint64_t sound = dmaSize ? start_sound() : 0u;
    constexpr uint64_t kPointers = 1u << 20; /* an AMD card reaches no other RAM than the window */
    const uint64_t kept = dmaSize > 64u << 20 &&
        altra::display::pointer_memory(dma + dmaSize - (sound ? windfall::kSoundBytes : 0u) - kPointers, kPointers) ? kPointers : 0u;
    windfall::publish({nub, vram, vramSize, regs, static_cast<uint32_t>(regsSize), 0u, static_cast<uint16_t>(g_real[0] >> 16),
                       static_cast<uint8_t>(g_real[2]), g_real[11], reinterpret_cast<IOMemoryDescriptor *>(buf),
                       static_cast<uint32_t>(romSize), dma, dmaSize, nullptr,
                       dmaSize ? 0u : WF_CAP_HOST_WINDOW, false,
                       navi && dmaSize ? +[] { start_dma(); } : nullptr, sound, kept});
}

/* System Information lists only PCI devices with a slot name. IOPCIFamily did not take one from a DeviceTree node
 * for this device (m13-gpupci4 to 6), so it goes on the nub once that exists. */
void name_slot(void *) {
    const auto obj = [](auto *p) { return reinterpret_cast<OSObject *>(p); };
    for (int i = 0; i < 600; ++i, kpi_IOSleep(100u)) {
        OSDictionary *match = kpi_IOService_serviceMatching("IOPCIDevice", nullptr);
        OSObject *props = kpi_OSDictionary_withCapacity(1u);
        OSObject *where = kpi_OSString_withCString("0:1:0");
        IOService *nub = nullptr;
        if (match && props && where && kpi_OSDictionary_setObject(props, "pcidebug", where) &&
            kpi_OSDictionary_setObject(obj(match), "IOPropertyMatch", props))
            nub = kpi_IOService_copyMatchingService(match);
        if (where) kpi_OSObject_release(where);
        if (props) kpi_OSObject_release(props);
        if (match) kpi_OSObject_release(obj(match));
        if (!nub) continue;
        OSData *slot = kpi_OSData_withBytes("Slot-1", 7u);
        const bool ok = slot && kpi_IORegistryEntry_setPropObj(nub, "AAPL,slot-name", obj(slot));
        if (slot) kpi_OSObject_release(obj(slot));
        klog("[ALTRA-GPU] slot name on the nub after %d ms: %d\n", i * 100, ok);
        start_driver(nub); /* attaching the accelerator retains the nub */
        kpi_OSObject_release(obj(nub));
        return;
    }
    klog("[ALTRA-GPU] no nub for 00:01.0 after 60 s\n");
}

uint32_t dword(const uint8_t *b, uint32_t i) {
    return b[4 * i] | b[4 * i + 1] << 8 | b[4 * i + 2] << 16 | static_cast<uint32_t>(b[4 * i + 3]) << 24;
}

/* UEFI leaves a card without addresses if it can't place one of its BARs, such as 128 GiB. Then the machine config has
 * what Linux chose for the card and for the bridge above it, and nothing has used either yet. False: don't touch the card. */
bool assign(uint64_t ecam, uint64_t cfg) {
    uint64_t at = 0, rom = 0;
    if (!machine::number("malum-gpu-bridge", &at)) return true; /* UEFI did it */
    uint8_t windows[16], bars[24];
    if (machine::property("malum-gpu-windows", windows, sizeof windows) != sizeof windows ||
        machine::property("malum-gpu-bars", bars, sizeof bars) != sizeof bars || !machine::number("malum-gpu-rom", &rom))
        return false;
    MmioRegion bridge{};
    if (!bridge.map(ecam + at, 0x1000u)) return false;
    const uint32_t command = bridge.rd32(4u) & 0xFFFFu, buses = bridge.rd32(0x18u);
    if ((bridge.rd32(0xCu) >> 16 & 0x7Fu) != 1u || (buses >> 8 & 0xFFu) != (cfg >> 20 & 0xFFu)) {
        klog("[ALTRA-GPU] %#llx is not the bridge above the card, buses %#x\n", static_cast<unsigned long long>(at), buses);
        return false;
    }
    klog("[ALTRA-GPU] no addresses from UEFI: BAR0 %#x BAR1 %#x, bridge command %#x windows %#x %#x\n", g_ecam.rd32(0x10u),
         g_ecam.rd32(0x14u), command, bridge.rd32(0x20u), bridge.rd32(0x24u));
    /* Decode off everywhere first. Of the card's other functions only sound gets an address, and is turned on later. */
    if (g_ecam.rd32(0xCu) >> 16 & 0x80u) {
        for (uint32_t f = 1u; f < 8u; ++f) {
            MmioRegion other{};
            if (other.map(ecam + cfg + f * 0x1000u, 0x1000u) && (other.rd32(0u) & 0xFFFFu) != 0xFFFFu)
                other.wr16(4u, static_cast<uint16_t>(other.rd16(4u) & ~7u));
        }
    }
    g_ecam.wr16(4u, static_cast<uint16_t>(g_ecam.rd16(4u) & ~7u));
    bridge.wr16(4u, static_cast<uint16_t>(command & ~7u));
    for (uint32_t i = 0; i < 4u; ++i)
        bridge.wr32(0x20u + 4u * i, dword(windows, i));
    for (uint32_t i = 0; i < 6u; ++i)
        g_ecam.wr32(0x10u + 4u * i, dword(bars, i));
    g_ecam.wr32(0x30u, static_cast<uint32_t>(rom)); /* decode off */
    bool good = true;
    for (uint32_t i = 0; i < 4u; ++i)
        good = good && bridge.rd32(0x20u + 4u * i) == dword(windows, i);
    for (uint32_t i = 0; i < 6u; ++i)
        good = good && (dword(bars, i) & 1u || g_ecam.rd32(0x10u + 4u * i) == dword(bars, i)); /* I/O: nothing uses it */
    uint8_t sound[8]; /* its BAR0 and 1 */
    if (g_sound.valid() && machine::property("malum-gpu-sound-bars", sound, sizeof sound) == sizeof sound &&
        g_sound.rd32(8u) >> 16 == 0x0403u) {
        g_sound.wr32(0x10u, dword(sound, 0u));
        if ((dword(sound, 0u) & 6u) == 4u) g_sound.wr32(0x14u, dword(sound, 1u));
    }
    bridge.wr16(4u, static_cast<uint16_t>(command | 6u)); /* the card's own decode goes on in start_driver */
    klog("[ALTRA-GPU] addresses from the machine config: %s\n", good ? "set" : "NOT taken");
    return good;
}

/* Turns on memory decode and bus mastering on the bridges above the card, if the machine config lists them: an Arc's are
 * part of a switch on the card, and UEFI may leave bus mastering off where nothing booted from behind it. */
void open_bridges(uint64_t ecam) {
    uint8_t list[8u * 4u];
    const uint32_t bytes = machine::property("malum-gpu-bridges", list, sizeof list);
    for (uint32_t i = 0; i + 8u <= bytes && bytes <= sizeof list; i += 8u) {
        MmioRegion bridge{};
        if (!bridge.map(ecam + (dword(list, i / 4u) | static_cast<uint64_t>(dword(list, i / 4u + 1u)) << 32), 0x1000u)) return;
        const uint32_t command = bridge.rd32(4u), type = bridge.rd32(0xCu) >> 16 & 0x7Fu;
        klog("[ALTRA-GPU] bridge %#x command %#x buses %#x\n", bridge.rd32(0u), command & 0xFFFFu, bridge.rd32(0x18u));
        if (type != 1u) return;
        bridge.wr32(4u, (command & 0xFFFFu) | 6u); /* the upper half is write-1-to-clear status */
    }
}

bool prepare() {
    if (g_state != 0) return g_state == 1;
    g_state = -1;
    uint64_t ecam = 0, cfg = 0, id = 0;
    if (!machine::number("malum-gpu-ecam", &ecam) || !machine::number("malum-gpu-cfg", &cfg) ||
        !machine::number("malum-gpu-id", &id))
        return false; /* no GPU in machines/NAME.conf */
    if (!g_ecam.map(ecam + cfg, 0x1000u)) return false;
    if (g_ecam.rd32(0u) != static_cast<uint32_t>(id)) return false; /* not the card Linux saw, or not answering */
    /* Bit 25 at 0x488 of an Nvidia card shows its HD Audio function (Linux: quirk_nvidia_hda). UEFI may not have set it */
    if ((id & 0xFFFFu) == 0x10DEu && !(g_ecam.rd32(0x488u) & 1u << 25)) {
        g_ecam.wr32(0x488u, g_ecam.rd32(0x488u) | 1u << 25);
        klog("[ALTRA-GPU] sound function shown, header type %#x\n", g_ecam.rd32(0xCu) >> 16 & 0xFFu);
    }
    uint64_t sound = 0; /* a device of its own, as on an Arc; otherwise the card's second function */
    if (machine::number("malum-gpu-sound", &sound)) {
        if (!g_sound.map(ecam + sound, 0x1000u)) klog("[ALTRA-GPU] sound: could not map its config space\n");
    } else if ((cfg >> 12 & 7u) == 0u && (g_ecam.rd32(0xCu) >> 16 & 0x80u) && !g_sound.map(ecam + cfg + 0x1000u, 0x1000u))
        klog("[ALTRA-GPU] sound: could not map its config space\n");
    if (!assign(ecam, cfg)) return false;
    open_bridges(ecam);
    for (uint32_t i = 0; i < 64u; ++i)
        g_real[i] = g_cfg[i] = g_ecam.rd32(4u * i);
    klog("[ALTRA-GPU] id %#x class %#x BAR0 %#x:%#x BAR5 %#x\n", g_cfg[0], g_cfg[2] >> 8, g_cfg[5], g_cfg[4], g_cfg[9]);
    if (g_cfg[0] != static_cast<uint32_t>(id)) return false; /* not the card Linux saw, or not answering */
    for (uint32_t i = 4u; i <= 9u; ++i)
        g_cfg[i] = 0u;                     /* BARs: none */
    g_cfg[12] = 0u;                        /* expansion ROM: none */
    g_cfg[1] &= ~0x0007u;                  /* I/O, memory, bus master: off */
    set_byte(0x0Eu, byte_at(0x0Eu) & 0x7Fu); /* one function */
    set_byte(0x3Cu, 0xFFu);                /* interrupt line: unknown */
    set_byte(0x3Du, 0u);                   /* interrupt pin: none */
    hide_caps();
    g_state = 1;
    kpi_IOCreateThread(name_slot, nullptr);
    return true;
}

} // namespace

namespace malum::gpu_pci {

uint32_t read_dword(uint32_t reg) {
    if (!prepare()) return 0xFFFFFFFFu;
    return reg < 0x100u ? g_cfg[reg / 4u] : 0u; /* no extended capabilities */
}

void write(uint32_t reg, uint32_t width, uint32_t value) {
    static int logged;
    if (logged < 64) { /* what IOPCIFamily asks of the card, for bring-up */
        ++logged;
        klog("[ALTRA-GPU] write %#x/%u = %#x\n", reg, width, value);
    }
    if (reg >= 0x100u || !prepare()) return;
    /* the copy keeps Command's memory, bus master, parity, SERR and INTx-disable bits and the interrupt line, so
     * IOPCIFamily reads back what it wrote; the card itself is untouched */
    uint32_t writable = reg / 4u == 1u ? 0x0546u : reg / 4u == 15u ? 0xFFu : 0u;
    const uint32_t shift = 8u * (reg & 3u);
    writable &= (width == 4u ? 0xFFFFFFFFu : (1u << (8u * width)) - 1u) << shift;
    g_cfg[reg / 4u] = (g_cfg[reg / 4u] & ~writable) | ((value << shift) & writable);
}

} // namespace malum::gpu_pci

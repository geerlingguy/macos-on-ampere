#pragma once
/* Raspberry Pi 5 HDMI as a native macOS display: an IOMobileFramebufferLegacy subclass.
 *
 * Apple's IOMobileFramebufferLegacy implements the whole WindowServer protocol (IOMobileFramebufferUserClient,
 * swap queueing, notifications, power). A concrete display driver only supplies the hardware hooks, the way
 * Apple's own AppleParavirtDisplay does for virtual Macs: publish the display's attributes, take each queued
 * swap, put its surfaces on screen, and report completion. This file is that driver for the VideoCore HDMI
 * scanout buffer: layer 0 (WindowServer's composited frame) is copied to the scanout buffer and layer 1 (the
 * hardware cursor plane) is blended on top, once per HDMI vertical sync. */

#include <stdint.h>

namespace malum {
struct IOService;
struct IOLock;
} // namespace malum

namespace altra::display {
struct View;
}

namespace malum::display::iomfb {

struct Scanout {
    uint8_t *pixels; /* kernel mapping of the HDMI scanout buffer (BGRA8888, alpha ignored) */
    uint32_t width;
    uint32_t height;
    uint32_t stride;      /* bytes per row */
    uint32_t frame_bytes; /* stride * height */
    bool double_buffered; /* a second frame follows the first; flip() selects which one scans out */
    void (*flip)(uint32_t index) noexcept;
    IOLock *lock;         /* serialises scanout writes with the rest of the display code */
    uint32_t refresh_mhz; /* vertical refresh in millihertz (60000 for 60 Hz) */
    uint32_t width_cm, height_cm;
    const char *manufacturer; /* EDID PNP id, e.g. "SHP" */
    const char *product_name; /* EDID monitor name, may be empty */
    const uint8_t *edid;      /* 128-byte EDID base block, or null */
};

/* Create and attach the framebuffer service under `provider`, then start it on its own thread (start waits for
 * IOSurfaceRoot). Returns the service, or null if it could not be created. */
IOService *start(IOService *provider, const Scanout &scanout) noexcept;

#if TARGET_ALTRA
/* While the graphics card shows WindowServer's frames itself: draws the latest one into scanout.pixels too. */
void compose_vga() noexcept;

/* Or from the card's own copy of its frames in host memory (BGRA8888), which needs no surface and no lock. */
struct CardFrame {
    const uint8_t *va;
    uint32_t width, height, stride;
};
bool card_shows() noexcept;            /* the last swap was a page flip on the card */
uint32_t cursor_changes() noexcept;    /* a number that moves when WindowServer moves or changes the cursor */
void card_cursor() noexcept;           /* before a pass of card_row(): takes the cursor as it is now */
void card_row(uint32_t *out, const CardFrame &f, uint32_t y) noexcept; /* one row of scanout.pixels' size, 8-byte aligned */

/* A display mode the graphics card's monitor lists. */
struct Mode {
    uint32_t clock_khz;
    uint32_t width, h_front, h_sync, h_back;
    uint32_t height, v_front, v_sync, v_back;
    bool h_positive, v_positive;
};
/* A monitor was connected to the card: macOS sees a new display with these modes, the preferred one first. */
void set_modes(const uint8_t *edid, const Mode *modes, uint32_t count) noexcept;
/* The mode macOS picked last, and the size of the frames it draws; the result changes with each pick, 0 before the first. */
uint32_t wanted_mode(uint32_t &index, uint32_t &w, uint32_t &h) noexcept;

/* display_altra.hpp's displays(), view(), off() and monitor(); no modes: unplugged */
uint32_t displays() noexcept;
bool view(uint32_t display, altra::display::View &v) noexcept;
bool pointer_memory(uint64_t phys, uint64_t bytes) noexcept;
bool turned_off(uint32_t display) noexcept;
void set_monitor(uint32_t display, const uint8_t *edid, const Mode *modes, uint32_t count) noexcept;
/* The VGA's frames come from the card (true) although no swap of the first display says so. */
void card_frames(bool on) noexcept;
#endif

} // namespace malum::display::iomfb

// SPDX-License-Identifier: MIT
#pragma once
// graphics_altra.cpp's side of the RX 460's screen, for Windfall's accelerator (hosts/malum glue) and iomfb_pi5.cpp.

#include <stdint.h>
struct wf_display;

namespace altra::display {
constexpr uint32_t kDisplays = 4; // as many monitors as a card has

// Windfall's DISPLAYS (iomfb_pi5.cpp): a display of macOS's for each of several monitors on the card, which draws them all.
// The first is also the VGA's. What macOS shows there; the fields that Windfall's kernel/windfall_host.hpp wants, phys always 0.
#ifndef ALTRA_DISPLAY_VIEW // graphics_altra.cpp has it from both
#define ALTRA_DISPLAY_VIEW
struct View {
    uint64_t phys;
    uint32_t width, height, pitch, flip; // the mode; flip: its rate in mHz
    uint64_t cursor;
    int32_t cursor_x, cursor_y;
    uint32_t cursor_w, cursor_h, cursor_pitch;
    uint64_t swap; // the newest IOSurface's ID | a count << 32
};
#endif
uint32_t displays() noexcept;
bool view(uint32_t display, View &v) noexcept;
// Where the displays' pointer pictures go for the card to copy, a piece of its DMA window. False: no room
bool pointer_memory(uint64_t phys, uint64_t bytes) noexcept; // false: it has no monitor
bool off(uint32_t display) noexcept;           // turned off by macOS
void monitor(uint32_t display, const wf_display *d) noexcept; // null: it was unplugged
// Also copies the Astra's screen to `width` x `height` pixels at CPU physical address `phys`, `pitch` bytes per row,
// calling flush(ctx) after each pass that wrote something; phys 0 stops. False when the copy cannot be set up.
bool mirror(uint64_t phys, uint32_t width, uint32_t height, uint32_t pitch, void (*flush)(void *),
            void *ctx) noexcept;
// The cursor WindowServer shows (iomfb_pi5.cpp, Altra build), for the card's own cursor when the copy is off.
void cursor(const uint8_t *px, uint32_t stride, uint32_t w, uint32_t h, int32_t x, int32_t y) noexcept;
// True after the copy went off until cursor() runs: WindowServer sends a cursor only when it changes.
bool cursor_stale() noexcept;
// With the copy off: show the scanout buffer of the framebuffer just swapped in (its MalumScanoutSlot tag).
void flip(uint32_t slot) noexcept;
// Windfall's DISPLAY: the modes of a monitor connected to the card, macOS's pick with the size of its frames, and that the card shows it.
void modes(const wf_display &d) noexcept;
uint32_t wanted(uint32_t &index, uint32_t &w, uint32_t &h) noexcept;
void shown() noexcept;
// Windfall's VGA: the VGA shows this BGRA8 frame in the host window (its physical address and size) once the GPU reaches
// `fence`; w 0 stops that and returns once none is read. held: the offset still in use, ~0 for none.
bool vga_frame(uint64_t window, uint64_t bytes, uint64_t offset, uint32_t w, uint32_t h, uint32_t pitch, uint32_t fence,
               void *ctx, uint64_t &held) noexcept;
} // namespace altra::display

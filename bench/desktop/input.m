// SPDX-License-Identifier: GPL-3.0-or-later
// input KIND BUNDLE_ID [N] [MENU_X]: moves the mouse and types as a person would, and prints when (ns of the wall clock).
//   drag, resize, scroll: N seconds of motion in the app's front window (8)
//   steps, keys, menus: N single inputs at random moments (40)
// Needs the Accessibility permission; without it, it says so and stops, and never asks for it.
#import <AppKit/AppKit.h>

static uint64_t ns(void) { return clock_gettime_nsec_np(CLOCK_REALTIME); }
static void spin(double s) { [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:s]]; }
static void mark(const char *what) { printf("MARK %llu %s\n", ns(), what); fflush(stdout); }

static BOOL front_window(pid_t pid, CGRect *r) {
    NSArray *all = CFBridgingRelease(CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements, 0));
    for (NSDictionary *w in all) {
        CGRectMakeWithDictionaryRepresentation((CFDictionaryRef)w[(id)kCGWindowBounds], r);
        if ([w[(id)kCGWindowOwnerPID] intValue] == pid && [w[(id)kCGWindowLayer] intValue] == 0 && r->size.width > 200 && r->size.height > 100) return YES;
    }
    return NO;
}

static void mouse(CGEventType type, CGPoint p) {
    CGEventRef e = CGEventCreateMouseEvent(NULL, type, p, kCGMouseButtonLeft);
    CGEventPost(kCGHIDEventTap, e);
    CFRelease(e);
}

static void key(CGKeyCode code) {
    for (int down = 1; down >= 0; down--) {
        CGEventRef e = CGEventCreateKeyboardEvent(NULL, code, down);
        CGEventSetFlags(e, 0);
        CGEventPost(kCGHIDEventTap, e);
        CFRelease(e);
        usleep(20000);
    }
}

static BOOL in_front(NSRunningApplication *app) {
    return NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier == app.processIdentifier;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc < 3) { fprintf(stderr, "usage: input drag|resize|scroll|steps|keys|menus BUNDLE_ID [N] [MENU_X]\n"); return 2; }
        if (!CGPreflightPostEventAccess()) {
            fprintf(stderr, "no permission to send input: System Settings > Privacy & Security > Accessibility, for the program this runs in\n");
            return 3;
        }
        [NSApplication sharedApplication];
        NSString *kind = @(argv[1]);
        BOOL motion = [@[@"drag", @"resize", @"scroll"] containsObject:kind];
        double n = argc > 3 ? atof(argv[3]) : motion ? 8 : 40;
        NSRunningApplication *app = [NSRunningApplication runningApplicationsWithBundleIdentifier:@(argv[2])].firstObject;
        if (!app) { fprintf(stderr, "%s isn't running\n", argv[2]); return 1; }
        srand48(time(NULL));
        [app activateWithOptions:NSApplicationActivateAllWindows];
        spin(1.5);
        if (!in_front(app)) { fprintf(stderr, "%s didn't come to the front\n", argv[2]); return 1; }
        CGRect r = CGRectZero;
        if (![kind isEqual:@"menus"] && !front_window(app.processIdentifier, &r)) { fprintf(stderr, "no window\n"); return 1; }
        CGPoint title = CGPointMake(CGRectGetMidX(r) + r.size.width / 4, r.origin.y + 8);

        if ([kind isEqual:@"drag"] || [kind isEqual:@"resize"]) {
            BOOL size = [kind isEqual:@"resize"];
            CGPoint o = size ? CGPointMake(CGRectGetMaxX(r) - 3, CGRectGetMaxY(r) - 3) : title, p = o;
            mouse(kCGEventMouseMoved, o); spin(1);
            mouse(kCGEventLeftMouseDown, o); spin(0.3);
            mark("start");
            uint64_t t0 = ns();
            while (ns() - t0 < n * 1e9) {
                double t = (ns() - t0) / 1e9;
                p = CGPointMake(o.x - 150 * (1 - cos(t * 3)), o.y - (size ? 90 : -60) * (1 - cos(t * 3)));
                mouse(kCGEventLeftMouseDragged, p);
                usleep(8000);
            }
            mark("end");
            mouse(kCGEventLeftMouseUp, p);
        } else if ([kind isEqual:@"scroll"]) {
            mouse(kCGEventMouseMoved, CGPointMake(CGRectGetMidX(r), CGRectGetMidY(r))); spin(1);
            mark("start");
            uint64_t t0 = ns();
            while (ns() - t0 < n * 1e9) {
                CGEventRef e = CGEventCreateScrollWheelEvent(NULL, kCGScrollEventUnitPixel, 1, fmod((ns() - t0) / 1e9, 2) < 1 ? -24 : 24);
                CGEventSetIntegerValueField(e, kCGScrollWheelEventIsContinuous, 1);
                CGEventPost(kCGHIDEventTap, e);
                CFRelease(e);
                usleep(8000);
            }
            mark("end");
        } else if ([kind isEqual:@"steps"]) {
            CGPoint p = title;
            mouse(kCGEventMouseMoved, p); spin(0.6);
            mouse(kCGEventLeftMouseDown, p); spin(0.5);
            p.x += 12;
            mouse(kCGEventLeftMouseDragged, p); spin(0.5);
            for (int i = 0; i < n; i++) {
                spin(0.3 + drand48() * 0.1);
                p.x += i % 2 ? -24 : 24;
                mark("hit");
                mouse(kCGEventLeftMouseDragged, p); spin(0.3);
                mark("done");
            }
            mouse(kCGEventLeftMouseUp, p);
        } else if ([kind isEqual:@"keys"]) {
            for (int i = 0; i < n && in_front(app); i++) {
                spin(0.4 + drand48() * 0.1);
                mark("hit");
                key((CGKeyCode[]){0, 1, 2, 3, 49}[i % 5]); spin(0.3); // a s d f space, by place on the keyboard
                mark("done");
            }
        } else if ([kind isEqual:@"menus"]) {
            CGPoint o = CGPointMake(argc > 4 ? atof(argv[4]) : 130, 12);
            mouse(kCGEventMouseMoved, o);
            for (int i = 0; i < n; i++) {
                spin(0.8 + drand48() * 0.1);
                mark("hit");
                mouse(kCGEventLeftMouseDown, o); mouse(kCGEventLeftMouseUp, o); spin(0.6);
                mark("done");
                key(53); // Escape
            }
        } else return 2;
        spin(0.5);
        return 0;
    }
}

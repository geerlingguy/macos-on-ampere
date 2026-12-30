// SPDX-License-Identifier: GPL-3.0-or-later
// launch BUNDLE_ID...: per app: ms from the open request to its first window on screen, twice; quits what it started
#import <AppKit/AppKit.h>
static double now(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW) / 1e6; }
static void spin(double s) { [[NSRunLoop currentRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:s]]; }
static int windows(pid_t p) {
  int n = 0; NSArray *a = CFBridgingRelease(CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, 0));
  for (NSDictionary *w in a) { CGRect r; CGRectMakeWithDictionaryRepresentation((CFDictionaryRef)w[(id)kCGWindowBounds], &r);
    if ([w[(id)kCGWindowOwnerPID] intValue] == p && [w[(id)kCGWindowLayer] intValue] == 0 && [w[(id)kCGWindowAlpha] doubleValue] > 0.5 && r.size.width > 100 && r.size.height > 60) n++; }
  return n; }
int main(int c, char **v) { @autoreleasepool { [NSApplication sharedApplication]; NSWorkspace *ws = NSWorkspace.sharedWorkspace;
  for (int i = 1; i < c; i++) { NSString *b = @(v[i]); NSURL *u = [ws URLForApplicationWithBundleIdentifier:b]; if (!u) { printf("%-28s not found\n", v[i]); continue; }
    if ([NSRunningApplication runningApplicationsWithBundleIdentifier:b].count) { printf("%-28s already running, skipped\n", v[i]); continue; }
    for (int k = 0; k < 2; k++) { __block NSRunningApplication *app = nil; __block NSError *e = nil; __block double ready = 0; double t = now(), w = 0;
      NSWorkspaceOpenConfiguration *o = [NSWorkspaceOpenConfiguration configuration]; o.addsToRecentItems = NO;
      [ws openApplicationAtURL:u configuration:o completionHandler:^(NSRunningApplication *a, NSError *x) { app = a; e = x; ready = now(); }];
      while (now() - t < 45000) { spin(0.02); if (e) break; NSRunningApplication *r = app ?: [NSRunningApplication runningApplicationsWithBundleIdentifier:b].firstObject; if (r && windows(r.processIdentifier)) { w = now(); app = r; break; } }
      printf("%-28s %s window %7.0f ms\n", v[i], k ? "2nd" : "1st", w ? w - t : -1); fflush(stdout); spin(4);
      pid_t p = app.processIdentifier; [app terminate]; for (int j = 0; j < 40 && !app.terminated; j++) spin(0.1); if (!app.terminated && p > 1) { kill(p, SIGTERM); spin(2); if (!app.terminated) printf("   (pid %d did not quit)\n", p); } spin(2); } } } }

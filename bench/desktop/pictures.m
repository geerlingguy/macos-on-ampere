// SPDX-License-Identifier: GPL-3.0-or-later
// pictures: prints when (ns of the wall clock) the main display showed something new, until it is stopped.
// ScreenCaptureKit sends a complete frame only when the screen changed. Needs the Screen Recording permission; without it,
// it says so and stops, and never asks for it.
#import <AppKit/AppKit.h>
#import <ScreenCaptureKit/ScreenCaptureKit.h>
#include <mach/mach_time.h>

@interface Out : NSObject <SCStreamOutput, SCStreamDelegate>
@end
@implementation Out
- (void)stream:(SCStream *)s didOutputSampleBuffer:(CMSampleBufferRef)b ofType:(SCStreamOutputType)type {
    NSArray *all = (__bridge NSArray *)CMSampleBufferGetSampleAttachmentsArray(b, false);
    NSDictionary *info = all.firstObject;
    if (type != SCStreamOutputTypeScreen || [info[SCStreamFrameInfoStatus] intValue] != SCFrameStatusComplete) return;
    static mach_timebase_info_data_t base;
    if (!base.denom) mach_timebase_info(&base);
    double ago = ((double)mach_absolute_time() - [info[SCStreamFrameInfoDisplayTime] doubleValue]) * base.numer / base.denom;
    printf("%lld\n", (long long)clock_gettime_nsec_np(CLOCK_REALTIME) - (long long)ago);
    fflush(stdout);
}
- (void)stream:(SCStream *)s didStopWithError:(NSError *)e { fprintf(stderr, "stopped: %s\n", e.localizedDescription.UTF8String); exit(1); }
@end

int main(void) {
    @autoreleasepool {
        if (!CGPreflightScreenCaptureAccess()) {
            fprintf(stderr, "no permission to read the screen: System Settings > Privacy & Security > Screen & System Audio Recording, for the program this runs in\n");
            return 3;
        }
        [NSApplication sharedApplication];
        static SCStream *stream;
        static Out *out;
        out = [Out new];
        [SCShareableContent getShareableContentWithCompletionHandler:^(SCShareableContent *c, NSError *e) {
            SCDisplay *d = nil;
            for (SCDisplay *x in c.displays) if (x.displayID == CGMainDisplayID()) d = x;
            if (!d) { fprintf(stderr, "no display: %s\n", e.localizedDescription.UTF8String); exit(1); }
            SCStreamConfiguration *k = [SCStreamConfiguration new];
            k.width = 640; // small, so that the capture costs little
            k.height = 640 * d.height / d.width;
            k.minimumFrameInterval = CMTimeMake(1, 240);
            k.queueDepth = 8;
            k.showsCursor = NO;
            stream = [[SCStream alloc] initWithFilter:[[SCContentFilter alloc] initWithDisplay:d excludingWindows:@[]] configuration:k delegate:out];
            NSError *x = nil;
            [stream addStreamOutput:out type:SCStreamOutputTypeScreen sampleHandlerQueue:dispatch_queue_create("frames", 0) error:&x];
            [stream startCaptureWithCompletionHandler:^(NSError *y) {
                if (x || y) { fprintf(stderr, "no capture: %s\n", (x ?: y).localizedDescription.UTF8String); exit(1); }
                fprintf(stderr, "ready\n");
            }];
        }];
        [[NSRunLoop currentRunLoop] run];
    }
}

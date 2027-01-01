// SPDX-License-Identifier: GPL-3.0-or-later
// The smallest AppKit program: what every app pays before its own code
#import <AppKit/AppKit.h>
int main(void) { @autoreleasepool { [NSApplication sharedApplication]; return [NSFont systemFontOfSize:13] == nil; } }

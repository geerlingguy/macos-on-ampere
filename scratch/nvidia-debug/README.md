<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Path Tracer debug patch (scratch, not for merging)

`pathtracer-debug.patch` applies to `metal/device.m` of Windfall bed9b90. It logs the last 256 launches, the buffers of Path Tracer's kernels and what an app asks the device.

`WINDFALL_PT=1` turns the listing on. `WINDFALL_TEST_VENDOR=1` and `WINDFALL_TEST_NAME=NAME` change what the device answers, for diagnosis only. These two and the log of an app's questions and set calls are not compiled yet.

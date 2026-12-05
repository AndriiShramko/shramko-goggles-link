/* sanitize.sh: run LeakSanitizer before the bridge's _exit(), which otherwise skips the at-exit leak
 * check. Forced into sim_bridge.c only (clang -include), so it reaches only the bridge's own _exit().
 * Part of Shramko Goggles Link (AGPL-3.0-or-later). */
#include <unistd.h>
#if defined(__has_feature)
#if __has_feature(address_sanitizer)
#include <sanitizer/lsan_interface.h>
#define SIM_LSAN 1
#endif
#endif
__attribute__((noreturn)) static void sim_exit(int rc) {
#ifdef SIM_LSAN
    usleep(300000);                 /* let the detached threads see g_exit and return */
    __lsan_do_leak_check();
#endif
    _exit(rc);
}
#define _exit(rc) sim_exit(rc)

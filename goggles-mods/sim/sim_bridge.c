// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * sim_bridge.c — eyepiece_bridge for the goggles simulator (test tool only).
 *
 * Includes the unmodified bridge main file, renames its main() and adds a
 * synthetic head pose (SIM_POSE=1: a slow yaw/pitch sweep at 100 Hz, like
 * the MCU attitude stream), so the head-tracked paths run without goggles.
 * Everything else is the real bridge code; fake_hal.c stands in for the HAL.
 */
#include <math.h>
#define main bridge_main
#include "eyepiece_bridge.c"
#undef main

static void *sim_pose_thread(void *arg) {
    (void)arg;
    double hz = 100.0, t = 0.0;
    double amp_yaw = atof(getenv("SIM_POSE_YAW_DEG") ? getenv("SIM_POSE_YAW_DEG") : "20");
    double amp_pitch = atof(getenv("SIM_POSE_PITCH_DEG") ? getenv("SIM_POSE_PITCH_DEG") : "8");
    double period = atof(getenv("SIM_POSE_PERIOD_S") ? getenv("SIM_POSE_PERIOD_S") : "4");
    while (!g_exit) {
        double ph = 2.0 * 3.14159265358979 * t / period;
        on_pose((float)(amp_yaw * sin(ph)), (float)(amp_pitch * sin(2.0 * ph)), 0.0f);
        t += 1.0 / hz;
        usleep((useconds_t)(1e6 / hz));
    }
    return NULL;
}

int main(int argc, char **argv) {
    if (getenv("SIM_POSE") && atoi(getenv("SIM_POSE"))) {
        pthread_t t;
        pthread_create(&t, NULL, sim_pose_thread, NULL);
        pthread_detach(t);
    }
    return bridge_main(argc, argv);
}

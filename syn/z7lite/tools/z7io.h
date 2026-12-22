/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef AO486_Z7IO_H
#define AO486_Z7IO_H

/* 同一台客机的单张 NE2000. 没选 z7-io 时保持原来的网卡行为. */
typedef struct Z7Counters {
    uint32_t tag, pid, hz, ready, exchanges, rx, tx, full;
} Z7Counters;
extern volatile Z7Counters *z7_meters;

unsigned z7_row_pio(MemoryRegion *mr, uint8_t *ram, unsigned points);

#endif

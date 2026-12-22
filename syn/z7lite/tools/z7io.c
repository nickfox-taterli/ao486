/* SPDX-License-Identifier: GPL-2.0-or-later */
/* 这块板上用的 ISA 实验端口. 只把启用的两组端口接到 GP0, 其余寄存器不交给客机. */
#include "qemu/osdep.h"
#include "qemu/bswap.h"
#include "qapi/error.h"
#include "qemu/module.h"
#include "qemu/timer.h"
#include "hw/isa/isa.h"
#include "hw/qdev-properties.h"
#include "qom/object.h"
#include "z7io.h"

#define TYPE_Z7_IO "z7-io"
OBJECT_DECLARE_SIMPLE_TYPE(Z7IO, Z7_IO)

struct Z7IO {
    ISADevice parent_obj;
    MemoryRegion ports;
    volatile uint32_t *gp;
    char *stats;
    bool rows, complete;
    uint32_t lines, points, column, batched;
};

volatile Z7Counters *z7_meters;

static uint64_t z7_read(void *opaque, hwaddr address, unsigned size)
{
    Z7IO *s = opaque;
    switch (address) {
    case 0:
        return s->gp[10];
    case 4:
        return s->gp[11];
    case 8:
        return (uint32_t)qemu_clock_get_ms(QEMU_CLOCK_REALTIME);
    case 12:
        /* 报给网页的数也要来自 PL, 不能在 QEMU 里另外累加一份. */
        z7_meters->exchanges = s->gp[12];
        return z7_meters->exchanges;
    case 16:
        return 0x504c5257;
    case 20:
        return s->lines;
    case 24: {
        uint32_t p;
        if (!s->complete || s->column >= 640) {
            return UINT32_MAX;
        }
        /* 列号跟着结果一起从 BRAM 返回. 顺序不对就不再给客机计数. */
        s->gp[2] = s->column;
        p = s->gp[2];
        if ((p >> 22) != s->column || ((p >> 12) & 1023) > 768) {
            return UINT32_MAX;
        }
        s->points++;
        if (++s->column == 640) {
            if (++s->lines == 384) {
                fprintf(stderr, "Z7 BULK %u/%u\n", s->batched, s->points);
            }
        }
        return p;
    }
    case 28:
        s->complete = s->gp[1] == 0x4d424c30;
        return s->points | (s->complete ? 0 : 0x80000000u);
    default:
        return UINT32_MAX;
    }
}

static void z7_write(void *opaque, hwaddr address, uint64_t data, unsigned size)
{
    Z7IO *s = opaque;
    if (address == 4) {
        s->gp[11] = (uint32_t)data;
    } else if (address == 0) {
        s->gp[13] = data == 0x48545450;
        z7_meters->ready = s->gp[13];
    } else if (address == 28 && !data) {
        s->gp[10] = 0;
        s->column = 640;
        s->lines = s->points = s->batched = 0;
        s->complete = false;
    } else if (s->column == 640) {
        if (address == 20) {
            s->gp[3] = data & 0xffff;
        } else if (address == 16) {
            s->complete = false;
            s->column = 0;
            s->gp[1] = data;
        }
    }
}

static const MemoryRegionOps z7_ops = {
    .read = z7_read,
    .write = z7_write,
    .valid.min_access_size = 4,
    .valid.max_access_size = 4,
    .impl.min_access_size = 4,
    .impl.max_access_size = 4,
    .endianness = DEVICE_LITTLE_ENDIAN,
};

/* 同一行里才省掉端口分派. 逐点照常查列号, 最后一个留给普通读来收尾. */
unsigned z7_row_pio(MemoryRegion *mr, uint8_t *ram, unsigned points)
{
    Z7IO *s;

    if (!mr || mr->ops != &z7_ops) {
        return 0;
    }
    s = mr->opaque;
    if (!s->rows || !s->complete || s->column >= 639) {
        return 0;
    }
    points = MIN(points, 639 - s->column);
    for (unsigned j = 0; j < points; j++) {
        stl_le_p(ram + j * 4, z7_read(s, 24, 4));
    }
    s->batched += points;
    return points;
}

static void z7_realize(DeviceState *dev, Error **errp)
{
    Z7IO *s = Z7_IO(dev);
    int fd;
    void *mem;
    volatile uint32_t *gp;
    if (!s->stats || z7_meters) {
        error_setg(errp, "z7-io 需要单独的 stats 文件, 只能接入一次");
        return;
    }
    fd = open("/dev/mem", O_RDWR | O_SYNC);
    if (fd < 0) {
        error_setg_errno(errp, errno, "打不开 GP0");
        return;
    }
    mem = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0x43c10000);
    close(fd);
    if (mem == MAP_FAILED) {
        error_setg(errp, "映射 GP0 失败");
        return;
    }
    gp = mem;
    if (gp[8] != 0x5a374104 || (gp[0] & 0x8000) || (gp[14] & 1) || gp[10] != 0x3031375a) {
        munmap(mem, 4096);
        error_setg(errp, "请停下 PL 核, 装入带实验端口的 HP0 位流");
        return;
    }
    if (s->rows && (gp[1] & ~1u) != 0x4d424c30) {
        munmap(mem, 4096);
        error_setg(errp, "协同渲染需要带行计算单元的 HP0 位流");
        return;
    }
    fd = open(s->stats, O_RDWR | O_CREAT | O_EXCL, 0600);
    if (fd < 0 || ftruncate(fd, sizeof(Z7Counters))) {
        error_setg_errno(errp, errno, "创建统计文件失败");
        if (fd >= 0) {
            close(fd);
        }
        munmap(mem, 4096);
        return;
    }
    mem = mmap(NULL, sizeof(Z7Counters), PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    if (mem == MAP_FAILED) {
        munmap((void *)gp, 4096);
        error_setg(errp, "统计文件映射失败");
        return;
    }
    s->gp = gp;
    gp[10] = 0;
    s->column = 640;
    z7_meters = mem;
    z7_meters->pid = getpid();
    z7_meters->hz = gp[15];
    z7_meters->tag = gp[10];
    memory_region_init_io(&s->ports, OBJECT(dev), &z7_ops, s, TYPE_Z7_IO, s->rows ? 32 : 16);
    isa_register_ioport(ISA_DEVICE(dev), &s->ports, 0x4860);
}

static void z7_unrealize(DeviceState *dev)
{
    Z7IO *s = Z7_IO(dev);
    munmap((void *)s->gp, 4096);
    munmap((void *)z7_meters, sizeof(Z7Counters));
    z7_meters = NULL;
}

static const Property z7_properties[] = {
    DEFINE_PROP_STRING("stats", Z7IO, stats),
    DEFINE_PROP_BOOL("rows", Z7IO, rows, false),
};

static void z7_class_init(ObjectClass *klass, void *opaque)
{
    DeviceClass *dc = DEVICE_CLASS(klass);
    dc->realize = z7_realize;
    dc->unrealize = z7_unrealize;
    dc->hotpluggable = false;
    device_class_set_props(dc, z7_properties);
    set_bit(DEVICE_CATEGORY_MISC, dc->categories);
}

static const TypeInfo z7_info = {
    .name = TYPE_Z7_IO,
    .parent = TYPE_ISA_DEVICE,
    .instance_size = sizeof(Z7IO),
    .class_init = z7_class_init,
};
static void z7_register(void)
{
    type_register_static(&z7_info);
}
type_init(z7_register)

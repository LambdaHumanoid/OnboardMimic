#pragma once
#include <cstdlib>
#include <cstdint>
#include <ctime>
#include <sys/mman.h>
#include <sys/stat.h>

// Single writer (policy main thread). The parent only snapshots on failure.
// No extra CUDA synchronization, response bytes or per-stage file writes.
namespace om_tick {
struct Mark {
    std::uint64_t generation, stage, wall, cpu;
};
static_assert(sizeof(Mark)==32);
inline Mark* attach() {
    const char* value=std::getenv("OM_ANCHOR_TRACE_FD");
    if (!value) return nullptr;
    int fd=std::atoi(value);
    struct stat info{};
    if (fd<3 || fstat(fd,&info) || info.st_size!=4096) return nullptr;
    auto p=mmap(nullptr,4096,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    return p==MAP_FAILED ? nullptr : static_cast<Mark*>(p);
}
inline std::uint64_t nanos(clockid_t id) {
    timespec t{};
    clock_gettime(id,&t);
    return std::uint64_t(t.tv_sec)*1000000000+t.tv_nsec;
}
struct Trace {
    Mark* data=attach();
    unsigned count=0;
    std::uint64_t generation=0;
    void mark(unsigned stage) {
        if (!data || !generation || count>=32) return;
        auto& entry=data[count++];
        entry.stage=stage;
        entry.cpu=nanos(CLOCK_THREAD_CPUTIME_ID);
        entry.wall=nanos(CLOCK_MONOTONIC);
        __atomic_store_n(&entry.generation,generation,__ATOMIC_RELEASE);
    }
    void begin(std::uint64_t tick) {
        generation=tick+1;
        count=0;
        mark(1);
    }
};
inline Trace trace;
}

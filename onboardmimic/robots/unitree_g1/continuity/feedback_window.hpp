#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <deque>
#include <cstdlib>

namespace rxdiag {
using Time = int64_t; // microseconds
constexpr Time gap = 50000, pre = 3000000, post = 2000000;
constexpr unsigned lanes = 5;
struct Row {
    Time mono=0, wall=0, lag=0, mux_at=0;
    int healthy=-1; // bit 0 primary, bit 1 standby; -1 unknown
    unsigned drops=0, invalid=0, trigger=0;
    std::array<unsigned,lanes> packets{};
    std::array<Time,lanes> last{}, max_gap{};
};
inline int classify(unsigned port,unsigned length,unsigned primary,unsigned standby) {
    if(port==7401 && length==2188) return 4;
    if(port!=primary && port!=standby) return -1;
    if(length!=2188 && length!=156) return -1;
    return (port==primary?0:2)+(length==156);
}
struct Window {
    Row row;
    std::array<Time,lanes> last{};
    std::array<unsigned,lanes> seen{};
    std::deque<Row> history;
    Time deadline=0, mux=0, trigger_at=0, offset=0;
    unsigned silent=0;
    bool missing=false;
    int health=-1;
    void packet(int lane,Time stamp) {
        if(lane<0 || lane>=int(lanes)) return;
        if(stamp<=0 || stamp<last[lane]) { ++row.invalid;return; }
        const unsigned bit=1u<<lane;
        if(last[lane]){
            auto delta=stamp-last[lane];
            row.max_gap[lane]=std::max(row.max_gap[lane],delta);
            if(delta>=gap && seen[lane]>=100 && !(silent&bit)) row.trigger|=bit;
        }
        silent&=~bit;
        last[lane]=stamp;
        if(seen[lane]<100) ++seen[lane];
        ++row.packets[lane];
    }
    void relay(int mask,Time at) {
        if(health>=0 && (health & ~mask)) row.trigger|=32;
        health=mask; mux=at; missing=false;
    }
    bool sample(Time mono,Time wall,unsigned drops) {
        if(!history.empty() && std::abs((wall-mono)-offset)>10000) {
            row.trigger|=128; last={};seen={};silent=0;
        }
        offset=wall-mono;
        for(unsigned i=0;i<lanes;i++){
            unsigned bit=1u<<i;
            if(seen[i]>=100 && wall-last[i]>=gap && !(silent&bit)){
                row.trigger|=bit; silent|=bit;
            }
        }
        if(mux && mono-mux>350000 && !missing){row.trigger|=64;missing=true;}
        if(drops) row.trigger|=256;
        row.mono=mono;row.wall=wall;row.drops=drops;row.last=last;
        row.mux_at=mux;row.healthy=health;
        if(!deadline && row.trigger){trigger_at=mono;deadline=mono+post;}
        history.push_back(row);row={};
        const Time cutoff=(deadline?trigger_at:mono)-pre;
        while(history.size()>640 || history.front().mono<cutoff)history.pop_front();
        if(!deadline || mono<deadline) return false;
        deadline=0;return true;
    }
};
}

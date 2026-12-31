#include "onboardmimic/robots/unitree_g1/continuity/feedback_window.hpp"
#include <cassert>
using namespace rxdiag;
int main(){
    assert(classify(43000,2188,43000,48000)==0);
    assert(classify(48000,156,43000,48000)==3);
    assert(classify(7401,2188,43000,48000)==4);
    assert(classify(7401,156,43000,48000)==-1);
    assert(classify(45000,2188,43000,48000)==-1);
    Window w;
    auto fill=[&](Time t){
        for(int i=0;i<5;i++)for(int j=9;j>=0;j--)w.packet(i,t-j*1000);
    };
    int saved=0;
    for(Time t=10000;t<=7000000;t+=10000){
        // Both unicast readers and the multicast witness disappear together.
        bool lost=t>4000000 && t<=5200000;
        if(!lost)fill(t);
        w.relay(lost?0:3,t);
        if(w.sample(t,t,0)){
            ++saved;
            assert(w.trigger_at==4010000);
            assert(w.history.front().mono==1010000);
            assert(w.history.back().mono==6010000);
            unsigned bits=0;
            for(auto& row:w.history)bits|=row.trigger;
            assert(bits==63);
            assert(w.silent==0);
        }
    }
    assert(saved==1);
    // Missing relay while kernel timestamps remain continuous.
    for(Time t=7010000;t<=7400000;t+=10000){fill(t);w.sample(t,t,0);}
    assert(w.trigger_at==7360000 && w.silent==0);
    Window q;
    for(Time t=10000;t<=100000;t+=10000){
        for(int j=9;j>=0;j--)q.packet(0,t-j*1000);
        q.sample(t,t,0);
    }
    // Late userspace drain with timely arrivals must not trigger a packet gap.
    for(Time t=101000;t<=190000;t+=1000)q.packet(0,t);
    q.sample(190000,190000,0);
    assert(!q.deadline);
    q.packet(0,240000);
    q.sample(240000,240000,1);
    assert(q.history.back().trigger==257);
    q.sample(250000,270000,0);
    assert(q.history.back().trigger==128);
}

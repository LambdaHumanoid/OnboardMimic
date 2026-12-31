// Pipe-only acceptance sink: production protection core, no DDS/ROS/network.
#include "onboardmimic/robots/unitree_g1/native_bridge/protection_roll.hpp"
#include <iostream>
#include <time.h>
using namespace sonic_bridge;
int main(){
 std::array<uint8_t,wire_size> bytes{};ProtectedWriter writer;RollFeedback feedback;
 feedback.valid=true;uint64_t accepted=0;Packet last;
 while(std::cin.read(reinterpret_cast<char*>(bytes.data()),bytes.size())){
  timespec clock{};clock_gettime(CLOCK_MONOTONIC,&clock);
  uint64_t stamp=uint64_t(clock.tv_sec)*1000000000+clock.tv_nsec;
  double now=stamp/1e9;Packet packet;
  if(decode(bytes.data(),bytes.size(),stamp,packet)!=Parse::ok)return 2;
  feedback.captured=now;
  for(size_t i=0;i<29;++i)feedback.q[i]=packet.cmd.motor[i].q;
  if(!accepted){if(!writer.reset(1,now-.05)||!writer.arm(1,0,feedback,now))return 3;}
  if(!writer.observe(packet,now,feedback)){
   std::cerr<<"Rejected seq="<<packet.seq<<" gap_ms="<<(now-writer.wbc.last_valid)*1000
            <<" packet_age_ms="<<(stamp-packet.send_ns)/1e6<<" fenced="<<writer.fenced
            <<" reason="<<writer.roll.reason<<std::endl;return 4;
  }
  const auto& output=writer.output();
  for(size_t i=0;i<29;++i){
   const auto& a=output.motor[i];const auto& b=packet.cmd.motor[i];
   if(a.mode!=b.mode||a.q!=b.q||a.kp!=b.kp||a.kd!=b.kd)return 5;
  }
  if(writer.observe(packet,now,feedback))return 6; // duplicate rejection
  auto foreign=packet;foreign.stream++;foreign.seq++;foreign.send_ns++;
  if(writer.observe(foreign,now+.000001,feedback))return 7;
  last=packet;++accepted;std::cout<<accepted<<std::endl;
 }
 if(!accepted)return 8;
 double now=feedback.captured;
 auto exited=writer;feedback.captured=now+.002;exited.advance(feedback,now+.002,true);
 if(!exited.fenced||!exited.takeover_requested||exited.roll.phase!=RollPhase::running)return 9;
 feedback.captured=now+.051;writer.advance(feedback,now+.051);
 if(!writer.fenced||!writer.takeover_requested||writer.roll.phase!=RollPhase::running)return 10;
 last.seq++;last.send_ns=uint64_t((now+.052)*1e9);
 if(writer.observe(last,now+.052,feedback))return 11;
 writer.cancel(1);if(!writer.estopped)return 12;
 std::cout<<"protection_checks_passed"<<std::endl;
}

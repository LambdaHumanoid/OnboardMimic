#include "operation_voice_queue.hpp"
#include <cassert>
using namespace sonic_bridge;
int main(){
 OperationVoiceQueue q;
 assert(q.push(operation_clip("planner"),1));assert(q.push(operation_clip("start"),1));
 assert(q.pop(1)==OperationClip::planner);assert(q.pop(1)==OperationClip::start);
 assert(q.push(OperationClip::pose,1));assert(q.pop(5)==OperationClip::none);
 assert(q.push(OperationClip::start,5));q.protection(true);
 assert(q.pop(5)==OperationClip::none);assert(!q.push(OperationClip::stop,5));
 q.protection(false);assert(q.push(OperationClip::stop,5));assert(q.pop(5)==OperationClip::stop);
 for(int i=0;i<8;++i)assert(q.push(OperationClip::pose,6));
 assert(!q.push(OperationClip::pose,6));
 bool rejected=false;try{operation_clip("other");}catch(...){rejected=true;}assert(rejected);
}

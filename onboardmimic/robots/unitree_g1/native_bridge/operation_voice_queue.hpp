#pragma once
#include <deque>
#include <mutex>
#include <string>
#include <stdexcept>
namespace sonic_bridge {
enum class OperationClip {none, planner, pose, start, stop};
inline OperationClip operation_clip(const std::string& name){
 if(name=="planner")return OperationClip::planner;
 if(name=="pose")return OperationClip::pose;
 if(name=="start")return OperationClip::start;
 if(name=="stop")return OperationClip::stop;
 throw std::runtime_error("unknown operation voice");
}
// Used only by the non-real-time RPC/audio threads; never the motor writer.
class OperationVoiceQueue {
 struct Item {OperationClip clip;double at;};
 std::mutex mutex;
 std::deque<Item> items;
 bool protected_audio=false;
 public:
 bool push(OperationClip clip,double now){
  std::lock_guard<std::mutex> lock(mutex);
  if(protected_audio||items.size()>=8||clip==OperationClip::none)return false;
  items.push_back({clip,now});return true;
 }
 void protection(bool active){
  std::lock_guard<std::mutex> lock(mutex);
  protected_audio=active;if(active)items.clear();
 }
 OperationClip pop(double now){
  std::lock_guard<std::mutex> lock(mutex);
  while(!items.empty()){
   auto next=items.front();items.pop_front();
   if(now>=next.at&&now-next.at<=3)return next.clip;
  }
  return OperationClip::none;
 }
};
}

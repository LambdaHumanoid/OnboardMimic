#include <cassert>
#include <vector>
#include <fstream>
#include <iostream>
#include "policy_parameters.hpp"
#include "motor_gain_profile.hpp"
int main(int argc, char** argv) {
  assert(argc==3);
  nlohmann::json a,b;
  std::ifstream(argv[1])>>a;std::ifstream(argv[2])>>b;
  const auto original=motor_gain_profile::Parse(a.dump());
  const auto updated=motor_gain_profile::Parse(b.dump());
  assert(original.id!=updated.id);
  // Bit-identical float gains to the existing compiled constants, all 29 joints.
  assert(original.kp==kps && original.kd==kds);
  assert(updated.kp==kps && updated.kd==kds);
  b["kp"][4]=b["kp"][4].get<double>()*1.5;
  const auto experimental=motor_gain_profile::Parse(b.dump());
  assert(experimental.kp[4]!=original.kp[4]);
  assert(motor_gain_profile::Parse(a.dump()).kp==original.kp);
  for(int i=0;i<29;++i)if(i!=4)assert(experimental.kp[i]==original.kp[i]);
  for(int test=0;test<8;++test){
    auto bad=a;
    switch(test){
      case 0:bad["kp"][0]=-1;break;
      case 1:bad["kd"][0]=0;break;
      case 2:bad["kp"][0]=true;break;
      case 3:bad["kp"][0]=1e100;break;
      case 4:bad["kp"].erase(bad["kp"].begin());break;
      case 5:bad["joint_order"]="isaaclab";break;
      case 6:bad.erase("kd");break;
      case 7:bad["kp"][0]=nullptr;break;
    }
    bool rejected=false;try{motor_gain_profile::Parse(bad.dump());}catch(const std::exception&){rejected=true;}
    assert(rejected);
  }
  std::cout<<"Gain profiles: float-exact defaults, independent edits, invalid input rejection PASS\n";
}

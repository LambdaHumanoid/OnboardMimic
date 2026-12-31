// Passive Linux ingress observer. Never participates in DDS or motor control.
#include "feedback_socket.hpp"
#include "feedback_window.hpp"
#include <linux/capability.h>
#include <sys/syscall.h>
#include <msgpack.hpp>
#include <zmq.h>
#include <fstream>
#include <iostream>
#include <string>
#include <time.h>
#include <csignal>
#include <sys/stat.h>
#include <map>
using namespace rxdiag;

static Time us(clockid_t clock) {
    timespec t{};
    require_rx(!clock_gettime(clock,&t),"clock");
    return t.tv_sec*1000000LL+t.tv_nsec/1000;
}

static void collect(int fd,Window& w,unsigned primary,unsigned standby) {
    for(unsigned n=0;n<2048;n++){
        unsigned char header[28];
        alignas(cmsghdr) char control[CMSG_SPACE(sizeof(timespec))];
        iovec data{header,sizeof(header)};
        msghdr msg{};
        msg.msg_iov=&data;msg.msg_iovlen=1;
        msg.msg_control=control;msg.msg_controllen=sizeof(control);
        ssize_t length=recvmsg(fd,&msg,MSG_DONTWAIT);
        if(length<0 && (errno==EAGAIN || errno==EINTR)) break;
        require_rx(length>=0,"read headers");
        if(length!=28){++w.row.invalid;continue;}
        int lane=classify(header[22]*256+header[23],header[24]*256+header[25],primary,standby);
        if(lane<0) continue;
        Time stamp=0;
        for(auto c=CMSG_FIRSTHDR(&msg);c;c=CMSG_NXTHDR(&msg,c)){
            if(c->cmsg_level!=SOL_SOCKET || c->cmsg_type!=SCM_TIMESTAMPNS) continue;
            timespec t{};std::memcpy(&t,CMSG_DATA(c),sizeof(t));
            stamp=t.tv_sec*1000000LL+t.tv_nsec/1000;
        }
        w.packet(lane,stamp);
        if(stamp>0) w.row.lag=std::max(w.row.lag,us(CLOCK_REALTIME)-stamp);
    }
}

static void continuity(void* sub,Window& w) {
    char buf[4096];
    for(int i=0;i<64;i++){
        int n=zmq_recv(sub,buf,sizeof(buf),ZMQ_DONTWAIT);
        if(n<0)break;
        int more=0;size_t len=sizeof(more);
        if(zmq_getsockopt(sub,ZMQ_RCVMORE,&more,&len) || more)continue;
        if(n>int(sizeof(buf)))continue;
        try{
            auto packed=msgpack::unpack(buf,n);
            auto x=packed.get().as<std::map<std::string,msgpack::object>>();
            auto h=x.at("healthy").as<std::map<std::string,bool>>();
            w.relay(int(h.at("primary"))+2*int(h.at("standby")),Time(x.at("at").as<double>()*1e6));
        } catch(const std::exception&){++w.row.invalid;}
    }
}

template<class T> static void array_json(std::ostream& out,const T& items){
    out<<'[';bool first=true;
    for(auto value:items){if(!first)out<<',';out<<value;first=false;}
    out<<']';
}
static void save(const Window& w,unsigned primary,unsigned standby,unsigned slot){
    auto name="gap-"+std::to_string(slot%32)+".jsonl";
    auto temp=name+".tmp";
    std::ofstream f(temp,std::ios::trunc);
    f<<"{\"trigger_mono_us\":"<<w.trigger_at<<",\"ports\":["<<primary<<','<<standby<<",7401]}\n";
    for(const auto& r:w.history){
        f<<"{\"mono_us\":"<<r.mono<<",\"wall_us\":"<<r.wall<<",\"mux_us\":"<<r.mux_at
         <<",\"healthy\":"<<r.healthy<<",\"trigger\":"<<r.trigger<<",\"drops\":"<<r.drops
         <<",\"invalid\":"<<r.invalid<<",\"lag_us\":"<<r.lag<<",\"packets\":";
        array_json(f,r.packets);f<<",\"last_wall_us\":";array_json(f,r.last);
        f<<",\"max_gap_us\":";array_json(f,r.max_gap);f<<"}\n";
    }
    f.close();
    require_rx(f.good() && !std::rename(temp.c_str(),name.c_str()),"save diagnostic");
    std::cout<<"saved "<<name<<" trigger_mono_us="<<w.trigger_at<<std::endl;
}

static volatile std::sig_atomic_t manual=0;
static void snapshot(int){manual=1;}
static unsigned next_slot(){
    time_t oldest=0;unsigned slot=0;
    for(unsigned i=0;i<32;i++){
        struct stat st{};
        auto path="gap-"+std::to_string(i)+".jsonl";
        if(stat(path.c_str(),&st))return i;
        if(!i || st.st_mtime<oldest){oldest=st.st_mtime;slot=i;}
    }
    return slot;
}

int main(int argc,char** argv){
    if(argc!=5)return 64;
    unsigned primary=std::stoul(argv[3]),standby=std::stoul(argv[4]);
    if(primary==standby || primary>65535 || standby>65535 || std::min(primary,standby)<=7401)return 64;
    int fd=feedback_socket(argv[1],argv[2]);
    // Drop CAP_NET_RAW immediately after locking the filter and binding.
    __user_cap_header_struct cap{_LINUX_CAPABILITY_VERSION_3,0};
    __user_cap_data_struct empty[2]{};
    require_rx(!syscall(SYS_capset,&cap,empty),"drop capabilities");
    auto ctx=zmq_ctx_new();
    auto sub=zmq_socket(ctx,ZMQ_SUB);int limit=16;
    require_rx(sub && !zmq_setsockopt(sub,ZMQ_RCVHWM,&limit,sizeof(limit))
        && !zmq_setsockopt(sub,ZMQ_SUBSCRIBE,"rt/continuity",13)
        && !zmq_connect(sub,"tcp://127.0.0.1:16660"),"continuity");
    std::signal(SIGUSR1,snapshot);
    Window w;unsigned dropped=0;
    std::array<unsigned,lanes> counts{};
    Time next=us(CLOCK_MONOTONIC)+2000000;
    for(;;){
        usleep(10000);
        collect(fd,w,primary,standby);
        continuity(sub,w);
        tpacket_stats stats{};socklen_t len=sizeof(stats);
        require_rx(!getsockopt(fd,SOL_PACKET,PACKET_STATISTICS,&stats,&len),"statistics");
        dropped+=stats.tp_drops;
        for(unsigned i=0;i<lanes;i++)counts[i]+=w.row.packets[i];
        auto now=us(CLOCK_MONOTONIC);
        if(manual){manual=0;w.row.trigger|=512;}
        if(w.sample(now,us(CLOCK_REALTIME),stats.tp_drops))save(w,primary,standby,next_slot());
        if(now>=next){
            std::cout<<"mono_us="<<now<<" packets=";array_json(std::cout,counts);
            std::cout<<" drops="<<dropped<<" mux_mask="<<w.health<<" silent_mask="<<w.silent<<std::endl;
            counts={};dropped=0;next=now+30000000;
        }
    }
}

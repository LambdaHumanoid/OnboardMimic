#pragma once
#include <arpa/inet.h>
#include <linux/filter.h>
#include <linux/if_packet.h>
#include <linux/if_ether.h>
#include <net/if.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cstdio>
#include <cstdlib>
#include <cerrno>
#include <cstring>
#include <cstdint>

inline void require_rx(bool ok,const char* what) {
    if(!ok){perror(what);std::exit(1);}
}

// SOCK_DGRAM starts at the IP header. Only untagged IPv4 without IP
// options, first UDP fragment, and RTPS magic from the configured peer.
// No packet contents after the UDP header reach userspace.
inline int feedback_socket(const char* nic,const char* peer) {
    in_addr src{};
    if(inet_pton(AF_INET,peer,&src)!=1 || !src.s_addr) std::exit(64);
    int fd=socket(AF_PACKET,SOCK_DGRAM|SOCK_CLOEXEC|SOCK_NONBLOCK,0);
    require_rx(fd>=0,"packet socket");
    sock_filter rules[]={
        BPF_STMT(BPF_LD|BPF_B|BPF_ABS,0),
        BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,0x45,0,9),
        BPF_STMT(BPF_LD|BPF_B|BPF_ABS,9),
        BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,IPPROTO_UDP,0,7),
        BPF_STMT(BPF_LD|BPF_H|BPF_ABS,6),
        BPF_JUMP(BPF_JMP|BPF_JSET|BPF_K,0x1fff,5,0),
        BPF_STMT(BPF_LD|BPF_W|BPF_ABS,12),
        BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,ntohl(src.s_addr),0,3),
        BPF_STMT(BPF_LD|BPF_W|BPF_ABS,28),
        BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,0x52545053,0,1),
        BPF_STMT(BPF_RET|BPF_K,28),
        BPF_STMT(BPF_RET|BPF_K,0)
    };
    sock_fprog prog{sizeof(rules)/sizeof(*rules),rules};
    require_rx(!setsockopt(fd,SOL_SOCKET,SO_ATTACH_FILTER,&prog,sizeof(prog)),"attach");
    int one=1,buf=2*1024*1024;
    require_rx(!setsockopt(fd,SOL_SOCKET,SO_LOCK_FILTER,&one,sizeof(one)),"lock");
    require_rx(!setsockopt(fd,SOL_SOCKET,SO_TIMESTAMPNS,&one,sizeof(one)),"timestamp");
    require_rx(!setsockopt(fd,SOL_SOCKET,SO_RCVBUF,&buf,sizeof(buf)),"buffer");
    sockaddr_ll addr{};
    addr.sll_family=AF_PACKET;addr.sll_protocol=htons(ETH_P_IP);
    addr.sll_ifindex=if_nametoindex(nic);
    require_rx(addr.sll_ifindex>0,"interface");
    require_rx(!bind(fd,reinterpret_cast<sockaddr*>(&addr),sizeof(addr)),"bind");
    return fd;
}

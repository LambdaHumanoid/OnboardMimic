#pragma once
#include <thread>
#include <sys/socket.h>
#include <unistd.h>
#include <string>
#include <stdexcept>
#include <cstdlib>

void planner_thread(int, std::string, std::string);

// Start only after the policy has reserved stdout and initialized TensorRT.
// One CUDA primary context, separate execution contexts, streams and channels.
class SharedPlanner {
    int fd = -1;
    std::thread thread;
public:
    SharedPlanner() {
        const char* channel = std::getenv("OM_ANCHOR_PLANNER_FD");
        if (!channel) return; // numerical comparison or standalone WBC
        fd = std::stoi(channel);
        if (fd < 3 || !std::getenv("OM_ANCHOR_PLANNER_MODEL") || !std::getenv("OM_ANCHOR_PLANNER_XML"))
            throw std::runtime_error("Invalid planner channel");
        thread = std::thread(planner_thread,fd,std::string(std::getenv("OM_ANCHOR_PLANNER_MODEL")),
                             std::string(std::getenv("OM_ANCHOR_PLANNER_XML")));
    }
    bool active() const { return thread.joinable(); }
    ~SharedPlanner() {
        if (thread.joinable()) {
            shutdown(fd,SHUT_RDWR);
            thread.join();
            close(fd);
        }
    }
};

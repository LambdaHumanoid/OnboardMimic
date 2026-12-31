// Reference-only wrapper around Archon Robotics' pinned MotionBricks adapter.
// No DDS, robot connection, actuator messages or control authority.
#include "motionbricks_cpu.hpp"
#include "sparse_observation.hpp"
#include "planner_foot_separation.hpp"
#include <unistd.h>
#include <signal.h>
#include <sys/prctl.h>

using json = nlohmann::json;

static int serve_planner(const char* model, const char* xml, std::istream& requests,
                         std::ostream& protocol) {
    PlannerConfig config;
    config.version = 0;
    config.model_path = model;
    config.tuning = PlannerTuning::Load(config.model_path+".tuning.json");
    config.motion_look_ahead_steps = config.tuning.look_ahead_frames;
    Ort::Env env(ORT_LOGGING_LEVEL_WARNING,"om_motionbricks");
    Ort::AllocatorWithDefaultOptions alloc;
    LocomotionPlannerMotionBricks planner(env,alloc,config);
    planner.planner_state_.enabled = true;
    RobotFK fk(xml);
    SparseRobotLinkIndices links;
    int i=0;
    for (auto link : {"pelvis","left_wrist_yaw_link","right_wrist_yaw_link",
                      "left_ankle_roll_link","right_ankle_roll_link"}) {
        int index = fk.FindNodeIndex(link);
        if (index<0) throw std::runtime_error("Missing FK link");
        links[i++] = index;
    }
    protocol << config.tuning.Json().dump() << std::endl;
    std::string line;
    while (std::getline(requests,line)) {
        auto request = json::parse(line);
        if (request.at("reset").get<bool>()) {
            if (!planner.Initialize(request.at("quat").get<std::array<double,4>>(),
                                    request.at("q").get<std::array<double,29>>()))
                throw std::runtime_error("MotionBricks initialization failed");
        }
        auto& motion = planner.planner_motion_50hz_;
        const int frame = request.at("frame");
        const int mode = request.at("mode");
        const double speed = request.at("speed");
        const double yaw = request.at("yaw");
        const double turn = request.at("turn");
        const int ticks = request.at("ticks");
        if (frame<0 || frame>=motion.timesteps || mode<0 || mode>2 ||
            speed<0 || speed>.5 || ticks<1 || ticks>60 || std::abs(turn)>.8)
            throw std::runtime_error("Invalid MotionBricks command");
        for (int k=0;k<ticks;k++) {
            double a = yaw-(ticks-k-1)*.02*turn;
            planner.ObserveCommandHeading({cos(a),sin(a),0.},.02);
        }
        planner.ObserveReferenceTick(request.at("tick").get<uint64_t>(),.02);
        auto context = std::make_shared<MotionSequence>(motion);
        if (!planner.UpdatePlanning(frame, context, mode, speed, -1,
            request.at("move").get<std::array<float,3>>(),{float(cos(yaw)),float(sin(yaw)),0.f}))
            throw std::runtime_error("MotionBricks update failed");
        if (motion.timesteps<10 || motion.timesteps>128) throw std::runtime_error("Invalid plan length");
        PlannerFootSeparation constraint(fk,config.tuning.noncross_pairwise);
        constraint.Apply(motion,config.tuning.noncross_sole_margin_m);
        // Emit a compact stream of five poses per frame. The consumer selects
        // the same t-1..t+3 window as BuildSparseMotionWindow.
        std::vector<double> data;
        for (int t=0;t<motion.timesteps;t++) {
            SparseHumanWindow window;
            if (!BuildSparseMotionWindow(fk,motion,t,true,links,window))
                throw std::runtime_error("Invalid MotionBricks FK");
            for (int j=5;j<10;j++) {
                auto p=window.positions[j]; auto q=window.orientations[j];
                data.insert(data.end(),p.begin(),p.end());
                data.insert(data.end(),q.begin(),q.end());
            }
        }
        protocol << motion.timesteps << '\n';
        protocol.write(reinterpret_cast<const char*>(data.data()),data.size()*sizeof(double)).flush();
    }
    return 0;
}

#ifdef OM_SHARED_PLANNER
#include <ext/stdio_filebuf.h>
#include <sys/socket.h>
void planner_thread(int fd, std::string model, std::string xml) {
    try {
        __gnu_cxx::stdio_filebuf<char> rx(dup(fd),std::ios::in), tx(dup(fd),std::ios::out);
        if (!rx.is_open() || !tx.is_open()) throw std::runtime_error("MotionBricks channel");
        std::istream requests(&rx);
        std::ostream responses(&tx);
        responses.exceptions(std::ios::badbit | std::ios::failbit);
        serve_planner(model.c_str(),xml.c_str(),requests,responses);
    } catch (const std::exception& e) {
        std::cerr << "OM MotionBricks: " << e.what() << std::endl;
    }
    shutdown(fd,SHUT_RDWR);
}
#else
int main(int argc, char** argv) try {
    if (argc != 3) return 2;
    auto parent = getppid();
    if (prctl(PR_SET_PDEATHSIG, SIGTERM) || getppid()!=parent) return 3;
    std::ostream protocol(std::cout.rdbuf());
    std::cout.rdbuf(std::cerr.rdbuf());
    return serve_planner(argv[1],argv[2],std::cin,protocol);
} catch (const std::exception& e) {
    std::cerr << "OM MotionBricks: " << e.what() << std::endl;
    return 1;
}
#endif

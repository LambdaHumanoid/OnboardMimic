// Batch-one FP32 inference for Anchor on JetPack 5. No network or motor I/O.
#pragma once
#include "anchor_tick_trace.hpp"
#include <NvInfer.h>
#include <cuda_runtime.h>
#include <filesystem>
#include <fstream>
#include <cstring>
#include <memory>
#include <vector>
#include <string>
#include <iostream>
#include <stdexcept>
#include <algorithm>

namespace om_anchor {
using Type = nvinfer1::DataType;
struct Tensor {
    const char* name;
    std::vector<int> shape;
    Type type = Type::kFLOAT;
};
struct Log : nvinfer1::ILogger {
    void log(Severity level, const char* msg) noexcept override {
        if (level <= Severity::kWARNING) std::cerr << "Anchor TensorRT: " << msg << '\n';
    }
};
inline void check(cudaError_t code) {
    if (code != cudaSuccess) throw std::runtime_error(cudaGetErrorString(code));
}
struct Stream {
    cudaStream_t handle = nullptr;
    ~Stream() { if (handle) cudaStreamDestroy(handle); }
};
struct Free { void operator()(void* p) const { cudaFree(p); } };
struct FreeHost { void operator()(void* p) const { cudaFreeHost(p); } };
struct CapturedInference {
    cudaGraph_t graph = nullptr;
    cudaGraphExec_t executable = nullptr;
    ~CapturedInference() {
        if (executable) cudaGraphExecDestroy(executable);
        if (graph) cudaGraphDestroy(graph);
    }
};
class Network {
    inline static Log log;
    std::unique_ptr<nvinfer1::IRuntime> runtime;
    std::unique_ptr<nvinfer1::ICudaEngine> engine;
    std::vector<std::unique_ptr<void,Free>> buffers;
    std::vector<size_t> bytes;
    Stream stream;
    std::unique_ptr<nvinfer1::IExecutionContext> context;
    std::vector<std::unique_ptr<void,FreeHost>> staging;
    CapturedInference capture;
    size_t inputs;

    // The decoder has static shapes and permanent device addresses. Capture
    // only its kernels; host vectors and stack outputs change on every tick.
    void prepare_decoder() {
        for (auto size : bytes) {
            void* host = nullptr;
            check(cudaMallocHost(&host,size));
            staging.emplace_back(host);
        }
        for (size_t i=0;i<inputs;++i)
            check(cudaMemsetAsync(buffers[i].get(),0,bytes[i],stream.handle));
        if (!context->enqueueV3(stream.handle)) throw std::runtime_error("Decoder warmup failed");
        check(cudaStreamSynchronize(stream.handle));
        check(cudaStreamBeginCapture(stream.handle,cudaStreamCaptureModeThreadLocal));
        bool ok = context->enqueueV3(stream.handle);
        check(cudaStreamEndCapture(stream.handle,&capture.graph));
        if (!ok || !capture.graph) throw std::runtime_error("Decoder capture failed");
        check(cudaGraphInstantiate(&capture.executable,capture.graph,nullptr,nullptr,0));
        check(cudaGraphLaunch(capture.executable,stream.handle));
        check(cudaStreamSynchronize(stream.handle));
    }
public:
    Network(const char* file, const std::vector<Tensor>& io, size_t count, bool priority, bool graph_decoder=false)
        :inputs(count) {
        if (getInferLibVersion()!=NV_TENSORRT_VERSION)
            throw std::runtime_error("TensorRT header/runtime mismatch");
        const auto path = std::filesystem::read_symlink("/proc/self/exe").parent_path()/file;
        std::ifstream f(path,std::ios::binary|std::ios::ate);
        if (!f || f.tellg()<=0) throw std::runtime_error("Missing engine: "+path.string());
        std::vector<char> data(static_cast<size_t>(f.tellg()));
        if (!f.seekg(0).read(data.data(),data.size())) throw std::runtime_error("Engine read failed");
        runtime.reset(nvinfer1::createInferRuntime(log));
        if (runtime) engine.reset(runtime->deserializeCudaEngine(data.data(),data.size()));
        if (!engine || engine->getNbIOTensors()!=int(io.size()))
            throw std::runtime_error("Invalid engine: "+path.string());
        int low,high;
        check(cudaDeviceGetStreamPriorityRange(&low,&high));
        check(cudaStreamCreateWithPriority(&stream.handle,cudaStreamNonBlocking,priority?high:low));
        context.reset(engine->createExecutionContext());
        if (!context) throw std::runtime_error("Cannot create execution context");
        for (size_t i=0;i<io.size();++i) {
            const auto& spec=io[i];
            const auto name=spec.name;
            using Mode=nvinfer1::TensorIOMode;
            if (engine->getTensorIOMode(name)!=(i<inputs?Mode::kINPUT:Mode::kOUTPUT)
                || engine->getTensorDataType(name)!=spec.type
                || engine->getTensorFormat(name)!=nvinfer1::TensorFormat::kLINEAR
                || engine->getTensorLocation(name)!=nvinfer1::TensorLocation::kDEVICE)
                throw std::runtime_error(std::string("Invalid tensor: ")+name);
            nvinfer1::Dims dims{};
            dims.nbDims=int(spec.shape.size());
            std::copy(spec.shape.begin(),spec.shape.end(),dims.d);
            if (i<inputs && !context->setInputShape(name,dims))
                throw std::runtime_error(std::string("Invalid input: ")+name);
            const auto actual=context->getTensorShape(name);
            if (actual.nbDims!=dims.nbDims || !std::equal(spec.shape.begin(),spec.shape.end(),actual.d))
                throw std::runtime_error(std::string("Shape mismatch: ")+name);
            size_t size=spec.type==Type::kBOOL?1:4;
            for (int d:spec.shape) size*=d;
            void* device=nullptr;
            check(cudaMalloc(&device,size));
            buffers.emplace_back(device);
            bytes.push_back(size);
            if (!context->setTensorAddress(name,device)) throw std::runtime_error("Binding failed");
        }
        if (graph_decoder) prepare_decoder();
    }
    void run(std::initializer_list<const void*> in, std::initializer_list<void*> out, unsigned timing=0) {
        if (in.size()!=inputs || out.size()+inputs!=bytes.size()) throw std::runtime_error("Invalid I/O count");
        size_t i=0;
        if (timing) om_tick::trace.mark(timing+0);
        for (auto src:in) {
            if (capture.executable) src = std::memcpy(staging[i].get(),src,bytes[i]);
            check(cudaMemcpyAsync(buffers[i].get(),src,bytes[i],cudaMemcpyHostToDevice,stream.handle));
            ++i;
        }
        if (timing) om_tick::trace.mark(timing+1);
        if (capture.executable) check(cudaGraphLaunch(capture.executable,stream.handle));
        else if (!context->enqueueV3(stream.handle)) throw std::runtime_error("TensorRT inference failed");
        if (timing) om_tick::trace.mark(timing+2);
        for (auto dst:out) {
            if (capture.executable) dst = staging[i].get();
            check(cudaMemcpyAsync(dst,buffers[i].get(),bytes[i],cudaMemcpyDeviceToHost,stream.handle));
            ++i;
        }
        if (timing) om_tick::trace.mark(timing+3);
        check(cudaStreamSynchronize(stream.handle));
        if (capture.executable) {
            i=inputs;
            for (auto dst:out) {
                std::memcpy(dst,staging[i].get(),bytes[i]);
                ++i;
            }
        }
        if (timing) om_tick::trace.mark(timing+4);
    }
};
} // namespace om_anchor

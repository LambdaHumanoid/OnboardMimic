// D435 head or D405 wrist RGB-D preview. Run one process per camera.
#include <librealsense2/rs.hpp>
#include <librealsense2/rsutil.h>
#include <opencv2/core/ocl.hpp>
#include <opencv2/imgproc.hpp>
#include <opencv2/imgcodecs.hpp>
#include <chrono>
#include <csignal>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include "d435_preview_geometry.hpp"
#include "d435_preview_depth.hpp"

namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;
constexpr int width=640, height=480, fps=15;
volatile std::sig_atomic_t stopping=0;
void request_stop(int) { stopping=1; }

// A JPEG comment lets independent HTTP requests detect a crossed frame boundary.
void encode(const fs::path &file,const cv::Mat &image,uint64_t id) {
    std::vector<uchar> jpeg;
    if (!cv::imencode(".jpg",image,jpeg,{cv::IMWRITE_JPEG_QUALITY,82}))
        throw std::runtime_error("JPEG encoding failed");
    const unsigned char header[]={0xff,0xd8,0xff,0xfe,0,14,'O','M','P','1'};
    std::ofstream out;
    out.exceptions(std::ios::badbit|std::ios::failbit);
    out.open(file,std::ios::binary);
    out.write(reinterpret_cast<const char*>(header),sizeof(header));
    for(int n=7;n>=0;--n) out.put(static_cast<char>(id>>(8*n)));
    out.write(reinterpret_cast<const char*>(jpeg.data()+2),jpeg.size()-2);
    out.close();
}

// For rectified cameras precompute the rotated ray at every pixel corner.
// Translation still depends on the actual per-pixel depth, including parallax.
struct Registration {
    struct Ray { float x,y,z; };
    std::vector<Ray> rays;
    rs2_intrinsics dst;
    rs2_extrinsics extr;
    rs2::align sdk{RS2_STREAM_COLOR};
    bool checked=false;
    bool distorted=false;

    Registration(rs2_intrinsics src,rs2_intrinsics color,rs2_extrinsics transform)
        : dst(color),extr(transform) {
        for(auto k:{src,color}) {
            if(k.model!=RS2_DISTORTION_NONE && k.model!=RS2_DISTORTION_BROWN_CONRADY &&
               k.model!=RS2_DISTORTION_INVERSE_BROWN_CONRADY) return;
        }
        for(float c:src.coeffs) if(c!=0) return;
        for(float c:color.coeffs) if(c!=0) distorted=true;
        rays.reserve((width+1)*(height+1));
        const float *r=extr.rotation;
        for(int y=0;y<=height;++y)for(int x=0;x<=width;++x) {
            float u=(x-.5f-src.ppx)/src.fx, v=(y-.5f-src.ppy)/src.fy;
            rays.push_back({r[0]*u+r[3]*v+r[6],r[1]*u+r[4]*v+r[7],r[2]*u+r[5]*v+r[8]});
        }
    }

    cv::Mat reference(const rs2::frameset &pair) {
        auto frame=sdk.process(pair).as<rs2::frameset>().get_depth_frame();
        if(!frame || frame.get_width()!=width || frame.get_height()!=height)
            throw std::runtime_error("Missing registered depth");
        return cv::Mat(height,width,CV_16UC1,const_cast<void*>(frame.get_data()),frame.get_stride_in_bytes()).clone();
    }

    cv::Mat apply(const rs2::frameset &pair,const rs2::depth_frame &depth) {
        if(rays.empty()) return reference(pair);
        const auto *data=static_cast<const uint16_t*>(depth.get_data());
        auto out=project(data,depth.get_stride_in_bytes()/2,depth.get_units());
        if(!checked && cv::countNonZero(out)>width*height/20) {
            auto expected=reference(pair);
            // The SDK skips partial footprints. Compare the common interior.
            const cv::Rect interior(4,4,width-8,height-8);
            double match=1.-cv::countNonZero(expected(interior)!=out(interior))/double(interior.area());
            std::cout<<"registration_sdk_interior_match="<<match
                     <<" recovered_pixels="<<cv::countNonZero((expected==0)&(out!=0))<<std::endl;
            checked=true;
            if(match<.995){rays.clear();return expected;}
        }
        return out;
    }

    cv::Mat project(const uint16_t *data,int stride,float unit) const {
        cv::Mat out=cv::Mat::zeros(height,width,CV_16UC1);
        auto *pixels=out.ptr<uint16_t>();
        const int out_stride=out.step1();
        const float *t=extr.translation;
        for(int y=0;y<height;++y)for(int x=0;x<width;++x) {
            uint16_t value=data[y*stride+x];
            if(!value)continue;
            float d=value*unit;
            const auto *a=&rays[y*(width+1)+x], *b=a+width+2;
            float za=d*a->z+t[2], zb=d*b->z+t[2];
            if(za<=0 || zb<=0)continue;
            if(distorted) {
                // D405 color has lens distortion even with rectified depth.
                float p[2],q[2];
                const float pa[]={d*a->x+t[0],d*a->y+t[1],za};
                const float pb[]={d*b->x+t[0],d*b->y+t[1],zb};
                rs2_project_point_to_pixel(p,&dst,pa);
                rs2_project_point_to_pixel(q,&dst,pb);
                d435::rasterize(pixels,out_stride,width,height,p[0],p[1],q[0],q[1],value);
                continue;
            }
            d435::rasterize(pixels,out_stride,width,height,
                (d*a->x+t[0])/za*dst.fx+dst.ppx, (d*a->y+t[1])/za*dst.fy+dst.ppy,
                (d*b->x+t[0])/zb*dst.fx+dst.ppx, (d*b->y+t[1])/zb*dst.fy+dst.ppy, value);
        }
        return out;
    }
};

int main(int argc,char **argv) try {
    if((argc!=2 && argc!=4) || !fs::is_directory(argv[1]))
        throw std::runtime_error("Usage: preview DIR [--head|--left-wrist SDK_SERIAL]");
    const bool wrist=argc==4 && std::string(argv[2])=="--left-wrist";
    if(argc==4 && ((!wrist && std::string(argv[2])!="--head") || !*argv[3]))
        throw std::runtime_error("Expected camera role and RealSense serial");
    const fs::path dir=argv[1];
    const auto rgb_file=dir/(wrist?"left_wrist.jpg":"head.jpg");
    const auto depth_file=dir/(wrist?"left_wrist_depth.jpg":"depth.jpg");
    const auto rgb_temp=dir/("."+rgb_file.filename().string());
    const auto depth_temp=dir/("."+depth_file.filename().string());
    cv::setNumThreads(1);
    cv::ocl::setUseOpenCL(false);
    std::signal(SIGTERM,request_stop);
    std::signal(SIGINT,request_stop);
    rs2::context context;
    rs2::config config;
    if(argc==4) {
        // Binding by SDK serial avoids opening a second camera owned by another process.
        config.enable_device(argv[3]);
    } else {
        int count=0;
        for(auto d:context.query_devices()) {
            const std::string id=d.get_info(RS2_CAMERA_INFO_PRODUCT_ID);
            if(id!="0B07" && id!="0b07")continue;
            config.enable_device(d.get_info(RS2_CAMERA_INFO_SERIAL_NUMBER));
            ++count;
        }
        if(count!=1) throw std::runtime_error("Expected one D435");
    }
    config.enable_stream(RS2_STREAM_COLOR,width,height,RS2_FORMAT_YUYV,fps);
    config.enable_stream(RS2_STREAM_DEPTH,width,height,RS2_FORMAT_Z16,fps);
    rs2::pipeline pipe(context);
    auto profile=pipe.start(config);
    auto device=profile.get_device();
    const std::string pid=device.get_info(RS2_CAMERA_INFO_PRODUCT_ID);
    if(wrist ? (pid!="0B5B" && pid!="0b5b") : (pid!="0B07" && pid!="0b07"))
        throw std::runtime_error("Camera model does not match configured role");
    auto color=profile.get_stream(RS2_STREAM_COLOR).as<rs2::video_stream_profile>();
    auto depth=profile.get_stream(RS2_STREAM_DEPTH).as<rs2::video_stream_profile>();
    auto extrinsics=depth.get_extrinsics_to(color);
    std::cout<<(wrist?"D405":"D435")<<" alignment=color filtering=off depth_fx="<<depth.get_intrinsics().fx<<" color_fx="<<color.get_intrinsics().fx
             <<" tx_m="<<extrinsics.translation[0]<<std::endl;
    Registration registration(depth.get_intrinsics(),color.get_intrinsics(),extrinsics);
    auto start=Clock::now(),last=start;
    unsigned frames=0;
    double max_ms=0,max_skew=0;
    uint64_t prev_color=0,prev_depth=0;
    uint64_t native_pixels=0,measured_pixels=0;
    while(!stopping) {
        rs2::frameset pair;
        if(!pipe.try_wait_for_frames(&pair,500)) {
            if(Clock::now()-last>std::chrono::seconds(5)) throw std::runtime_error("Camera timeout");
            continue;
        }
        const auto began=Clock::now();
        if(began-last>std::chrono::seconds(5)) throw std::runtime_error("No fresh RGB-D pair");
        auto rgb=pair.get_color_frame();
        auto z=pair.get_depth_frame();
        if(!rgb || !z || rgb.get_frame_number()==prev_color || z.get_frame_number()==prev_depth) continue;
        double skew=std::abs(rgb.get_timestamp()-z.get_timestamp());
        if(rgb.get_frame_timestamp_domain()!=z.get_frame_timestamp_domain() ||
           !std::isfinite(skew) || skew>1000./(2*fps)) continue;
        prev_color=rgb.get_frame_number();
        prev_depth=z.get_frame_number();
        const cv::Mat raw=registration.apply(pair,z);
        cv::Mat yuv(height,width,CV_8UC2,const_cast<void*>(rgb.get_data()),rgb.get_stride_in_bytes());
        cv::Mat image;
        cv::cvtColor(yuv,image,cv::COLOR_YUV2BGR_YUY2);
        const cv::Mat view=wrist ? d435::colorize(raw,z.get_units(),.07,.60)
                                 : d435::colorize(raw,z.get_units());
        const uint64_t id=began.time_since_epoch().count();
        encode(rgb_temp,image,id);
        encode(depth_temp,view,id);
        if(Clock::now()-began>std::chrono::milliseconds(400)) continue;
        fs::rename(rgb_temp,rgb_file);
        fs::rename(depth_temp,depth_file);
        last=Clock::now();
        ++frames;
        measured_pixels+=cv::countNonZero(raw);
        native_pixels+=cv::countNonZero(cv::Mat(height,width,CV_16UC1,const_cast<void*>(z.get_data()),z.get_stride_in_bytes()));
        max_ms=std::max(max_ms,std::chrono::duration<double,std::milli>(last-began).count());
        max_skew=std::max(max_skew,skew);
        double seconds=std::chrono::duration<double>(last-start).count();
        if(seconds>=10.) {
            std::cout<<"paired_fps="<<frames/seconds<<" max_processing_ms="<<max_ms
                     <<" max_timestamp_delta_ms="<<max_skew<<" native_valid="<<native_pixels/double(width*height*frames)
                     <<" depth_valid="<<measured_pixels/double(width*height*frames)<<std::endl;
            native_pixels=measured_pixels=0;
            max_ms=max_skew=frames=0;
            start=last;
        }
    }
    // Release USB interfaces through the SDK before another producer starts.
    pipe.stop();
    return 0;
} catch(const std::exception &e) {
    std::cerr<<e.what()<<std::endl;
    return 1;
}

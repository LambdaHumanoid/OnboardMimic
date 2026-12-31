#include "../../scripts/d435_preview_geometry.hpp"
#include "../../scripts/d435_preview_depth.hpp"
#include <array>
#include <cassert>
#include <iostream>

int main() {
    std::array<uint16_t,24> plane{}; // 4x4 with two padding elements per row
    auto stamp=[&](float x0,float y0,float x1,float y1,uint16_t z) {
        d435::rasterize(plane.data(),6,4,4,x0,y0,x1,y1,z);
    };
    stamp(-3,-1,1.2f,1,1100);
    stamp(2,2,5,7,2100);
    stamp(-4,0,-.51f,2,50);
    stamp(0,3.5f,3,4,50);
    stamp(3.5f,2,5,3,50);
    stamp(0,-3,3,-.6f,50);
    stamp(-1,0,1,0,1300);
    stamp(3,3,7,4,800);
    stamp(0,0,4,4,0);
    const std::array<uint16_t,24> expected{1100,1100,0,0,0,0, 1100,1100,0,0,0,0,
                                          0,0,2100,2100,0,0, 0,0,2100,800,0,0};
    assert(plane==expected);
    // Non-contiguous camera rows, an isolated hole, a wide gap and both edges.
    cv::Mat storage(6, 16, CV_16UC1, cv::Scalar(1500));
    cv::Mat raw = storage(cv::Rect(2, 1, 11, 4));
    raw.at<uint16_t>(0, 0) = 0;
    raw.at<uint16_t>(1, 5) = 0;
    raw.row(2).colRange(3, 11).setTo(0);
    raw.at<uint16_t>(3, 0) = 250;
    raw.at<uint16_t>(3, 10) = 4000;
    const auto original = raw.clone();
    const auto view = d435::colorize(raw, .001f);
    assert(view.size() == raw.size() && view.type() == CV_8UC3);
    assert(cv::countNonZero(raw != original) == 0);
    for (int y = 0; y < raw.rows; ++y)
        for (int x = 0; x < raw.cols; ++x)
            assert((view.at<cv::Vec3b>(y,x) == cv::Vec3b(0,0,0)) == (raw.at<uint16_t>(y,x) == 0));
    assert(view.at<cv::Vec3b>(3,0)[2] > view.at<cv::Vec3b>(3,0)[0]);
    assert(view.at<cv::Vec3b>(3,10)[0] > view.at<cv::Vec3b>(3,10)[2]);
    raw.setTo(0);
    assert(cv::countNonZero(d435::colorize(raw, .001f).reshape(1)) == 0);
    // D405 reports 0.1 mm per unit on this device. Retain zeros and
    // distinguish distances that would saturate on the head camera scale.
    cv::Mat close=(cv::Mat_<uint16_t>(1,5) << 0,700,2000,6000,30000);
    auto wrist=d435::colorize(close,.0001f,.07,.60);
    assert(wrist.at<cv::Vec3b>(0,0)==cv::Vec3b(0,0,0));
    assert(wrist.at<cv::Vec3b>(0,1)!=wrist.at<cv::Vec3b>(0,2));
    assert(wrist.at<cv::Vec3b>(0,1)[2]>wrist.at<cv::Vec3b>(0,1)[0]);
    assert(wrist.at<cv::Vec3b>(0,3)==wrist.at<cv::Vec3b>(0,4));
    assert(wrist.at<cv::Vec3b>(0,3)[2]<wrist.at<cv::Vec3b>(0,3)[0]);
    std::cout << "D435 registration, depth, missing pixels, color scale and frame independence passed\n";
}

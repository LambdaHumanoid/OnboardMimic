#pragma once

#include <opencv2/imgproc.hpp>

namespace d435 {

// Display the registered Z16 pixels directly. Convert units only for the color ramp.
inline cv::Mat colorize(const cv::Mat &raw, float metres_per_unit,
                        double near_m=.25, double far_m=4.) {
    CV_Assert(raw.type() == CV_16UC1 && metres_per_unit > 0 && near_m < far_m);
    cv::Mat scale, view;
    raw.convertTo(scale, CV_8U, -255. * metres_per_unit / (far_m-near_m),
                  255. * far_m / (far_m-near_m));
    cv::applyColorMap(scale, view, cv::COLORMAP_JET);
    view.setTo(cv::Scalar::all(0), raw == 0);
    return view;
}

}  // namespace d435

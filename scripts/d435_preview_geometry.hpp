#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

namespace d435 {

// The two projected corners delimit an inclusive pixel footprint. Clip rather
// than discarding the whole footprint if only part of it falls outside.
inline bool clip_axis(float lo, float hi, int size, int &first, int &last) {
    if (!(lo <= hi && hi >= -.5f && lo < size-.5f)) return false;
    first = int(std::max(0.f, lo+.5f));
    last = int(std::min(float(size-1), hi+.5f));
    return first <= last;
}

inline void rasterize(uint16_t *out, int stride, int width, int height,
                      float left, float top, float right, float bottom, uint16_t depth) {
    int x0, x1, y0, y1;
    if (!depth || !clip_axis(left, right, width, x0, x1) ||
        !clip_axis(top, bottom, height, y0, y1)) return;
    for (int y=y0; y<=y1; ++y) {
        auto *row = out + y*stride;
        for (int x=x0; x<=x1; ++x)
            if (!row[x] || depth < row[x]) row[x] = depth;
    }
}

}  // namespace d435

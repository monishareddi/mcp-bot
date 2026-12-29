// Maths for the analytics server. pybind11 lets Python call these functions.
// assistant/engine.py has the same functions in Python as a backup.
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <algorithm>
#include <cmath>
#include <map>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace py = pybind11;
using Values = std::vector<double>;

static double median_of(Values v) {
    if (v.empty()) throw std::invalid_argument("no values");
    std::sort(v.begin(), v.end());
    const size_t n = v.size(), mid = n / 2;
    return n % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2.0;
}

py::dict summarize(const Values& v) {
    if (v.empty()) throw std::invalid_argument("no values");
    double total = 0;
    for (double x : v) total += x;
    const double mean = total / v.size();
    double ss = 0;
    for (double x : v) ss += (x - mean) * (x - mean);
    const auto mm = std::minmax_element(v.begin(), v.end());
    py::dict out;
    out["count"] = v.size();
    out["total"] = total;
    out["mean"] = mean;
    out["median"] = median_of(v);
    out["min"] = *mm.first;
    out["max"] = *mm.second;
    out["stdev"] = v.size() > 1 ? std::sqrt(ss / (v.size() - 1)) : 0.0;
    return out;
}

// Total per key, largest first (ties in alphabetical order).
std::vector<std::pair<std::string, double>> group_sum(const std::vector<std::string>& keys,
                                                      const Values& v) {
    if (keys.size() != v.size()) throw std::invalid_argument("keys and values differ in length");
    std::map<std::string, double> totals;
    for (size_t i = 0; i < v.size(); ++i) totals[keys[i]] += v[i];
    std::vector<std::pair<std::string, double>> out(totals.begin(), totals.end());
    std::stable_sort(out.begin(), out.end(),
                     [](const auto& a, const auto& b) { return a.second > b.second; });
    return out;
}

// Least-squares line through (0, y0), (1, y1), ...
py::dict linear_fit(const Values& y) {
    const size_t n = y.size();
    if (n < 2) throw std::invalid_argument("need at least two values");
    const double mx = (n - 1) / 2.0;
    double my = 0;
    for (double b : y) my += b;
    my /= n;
    double sxy = 0, sxx = 0, syy = 0;
    for (size_t i = 0; i < n; ++i) {
        sxy += (i - mx) * (y[i] - my);
        sxx += (i - mx) * (i - mx);
        syy += (y[i] - my) * (y[i] - my);
    }
    py::dict out;
    const double slope = sxy / sxx;
    out["slope"] = slope;
    out["intercept"] = my - slope * mx;
    out["r2"] = syy > 0 ? (sxy * sxy) / (sxx * syy) : 1.0;
    return out;
}

// Index and robust z-score (median / MAD) of every value beyond the threshold.
std::vector<std::pair<size_t, double>> find_outliers(const Values& v, double threshold) {
    std::vector<std::pair<size_t, double>> out;
    if (v.size() < 3) return out;
    const double med = median_of(v);
    Values dev;
    for (double x : v) dev.push_back(std::abs(x - med));
    const double mad = median_of(dev);
    if (mad == 0) return out;
    for (size_t i = 0; i < v.size(); ++i) {
        const double z = 0.6745 * (v[i] - med) / mad;
        if (std::abs(z) > threshold) out.emplace_back(i, z);
    }
    return out;
}

PYBIND11_MODULE(_engine, m) {
    m.def("summarize", &summarize);
    m.def("group_sum", &group_sum);
    m.def("linear_fit", &linear_fit);
    m.def("find_outliers", &find_outliers);
}

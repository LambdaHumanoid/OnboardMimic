#pragma once
#include <array>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <string>
#include <nlohmann/json.hpp>

// Normal WBC gains only. The independent protection writer never reads this.
namespace motor_gain_profile {
struct Profile {
  std::string id;
  std::array<float, 29> kp{}, kd{};
};

inline Profile Parse(const std::string& text) {
  const auto j = nlohmann::json::parse(text);
  if (!j.is_object() || j.size() != 5 || j.at("schema") != 1 ||
      j.at("joint_order") != "hardware" || !j.at("id").is_string())
    throw std::invalid_argument("Invalid motor gain profile schema/order");
  Profile p;
  p.id = j.at("id").get<std::string>();
  if (p.id.empty() || p.id.size() > 80)
    throw std::invalid_argument("Invalid motor gain profile id");
  for (const auto* name : {"kp", "kd"}) {
    const auto& values = j.at(name);
    if (!values.is_array() || values.size() != 29)
      throw std::invalid_argument("Motor gains require 29 hardware joints");
    auto& output = std::string(name) == "kp" ? p.kp : p.kd;
    for (std::size_t i = 0; i < output.size(); ++i) {
      if (!values[i].is_number())
        throw std::invalid_argument("Motor gains must be numeric");
      // Check before float conversion, including builds using -ffast-math.
      const double raw = values[i].get<double>();
      if (!(raw > 0 && raw <= std::numeric_limits<float>::max()))
        throw std::invalid_argument("Motor gains must be finite and positive");
      output[i] = static_cast<float>(raw);
      if (output[i] <= 0)
        throw std::invalid_argument("Motor gains underflow float precision");
    }
  }
  return p;
}
} // namespace motor_gain_profile

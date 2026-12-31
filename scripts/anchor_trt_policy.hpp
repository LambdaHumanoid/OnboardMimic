#pragma once
#include "anchor_trt.hpp"

// Keep the upstream JSONL, FK, feedback contract, and same-inference diagnostics.
class Engine {
    bool encoder;
    om_anchor::Network network;
public:
    json last_outputs;
    Engine(const char*, const char* output, int input_dim, int output_dim, bool diagnostics=false)
        :encoder(std::string(output)=="encoded_tokens"),
         network(encoder?"encoder.engine":"decoder.engine",
             encoder ? std::vector<om_anchor::Tensor>{{"obs_dict",{1,327}},{"encoded_tokens",{1,64}}}
                     : std::vector<om_anchor::Tensor>{{"obs_dict",{1,1319}},{"action",{1,29}},
                       {"feedback_reconstructed_near",{1,180}},{"feedback_selected_near",{1,180}},
                       {"feedback_error",{1,144}}},1,true,!encoder) {
        if (input_dim!=(encoder?327:1319) || output_dim!=(encoder?64:29) || diagnostics==encoder)
            throw std::runtime_error("Unexpected Anchor feedback contract");
    }
    std::vector<float> run(std::vector<float>& input) {
        if (input.size()!=(encoder?327:1319)) throw std::runtime_error("Input size mismatch");
        finite(input);
        std::vector<float> output(encoder?64:29);
        if (encoder) {
            network.run({input.data()},{output.data()},10);
        } else {
            std::array<float,180> reconstructed,selected;
            std::array<float,144> error;
            network.run({input.data()},{output.data(),reconstructed.data(),selected.data(),error.data()},20);
            finite(reconstructed); finite(selected); finite(error);
            last_outputs={{"action",output},{"feedback_reconstructed_near",reconstructed},
                          {"feedback_selected_near",selected},{"feedback_error",error}};
        }
        finite(output);
        return output;
    }
};

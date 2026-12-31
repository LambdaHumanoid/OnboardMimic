"""Extend the pinned inference-only policy without modifying upstream files."""
import hashlib


def with_replay(source):
    if hashlib.sha256(source).hexdigest() != '7c3fd1e655acb7b3452cb166bf38109892ea3f7613c6803598f5c53dcf94815d':
        raise ValueError('Unsupported Anchor policy source revision')
    text = source.decode()
    def replace(before, after):
        nonlocal text
        if text.count(before) != 1:
            raise ValueError('Anchor token integration point missing')
        text = text.replace(before, after)
    replace('metadata["managed_lifecycle_supported"]=true;',
            'metadata["managed_lifecycle_supported"]=true;metadata["om_token_replay"]=1;')
    replace('auto token=encode(encoder_input);\n            auto history=', '''
            const bool replay=request.contains("om_token");
            const double weight=replay?request.at("om_weight").get<double>():0.;
            if(replay && (!standing || managed || !feedback || !(weight>0 && weight<=1)))
                throw std::runtime_error("Invalid token replay state");
            auto token=replay?request.at("om_token").get<std::vector<float>>():encode(encoder_input);
            if(token.size()!=64)throw std::runtime_error("Invalid replay token");
            finite(token);
            auto history=''')
    replace('auto result=decode(decoder_input);\n            auto action=', '''
            std::vector<float> hold;
            if(replay){
                if(weight<1){
                    auto baseline=decoder_input;
                    auto standing_token=encode(encoder_input);
                    std::copy(standing_token.begin(),standing_token.end(),baseline.begin());
                    hold=decode(baseline).at("action").get<std::vector<float>>();
                    finite(hold);
                }
                std::fill(decoder_input.begin()+64,decoder_input.begin()+388,0.f);
                decoder_input.back()=0.f;
            }
            auto result=decode(decoder_input);
            auto action=''')
    replace('previous[i]=anchor::feedback::ProcessPolicyAction(action[i],feedback,clip_value);','''{
                previous[i]=anchor::feedback::ProcessPolicyAction(action[i],feedback,clip_value);
                if(!hold.empty()) previous[i]=weight*previous[i]+(1.-weight)*
                    anchor::feedback::ProcessPolicyAction(hold.at(i),feedback,clip_value);
            }''')
    return text

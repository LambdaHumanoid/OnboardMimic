# Anchor 1 · JetPack 5 TensorRT

## 推理路径 / Inference path

Anchor 1 的 WBC 和 MotionBricks 可以独立选择 CPU 或 TensorRT。Jetson 新安装默认使用 CPU 单线程 WBC 和独立的 TensorRT Planner。GPU 版本用 FP32 并关闭 TF32，保留原生历史、参考坐标系、反馈误差和 OM 保护输出。下列命令只生成和验证候选配置。

Anchor 1 supports independent CPU and TensorRT selection for the WBC and MotionBricks. New Jetson installations default to a single-threaded CPU WBC and a separate TensorRT Planner. GPU inference uses FP32 with TF32 disabled. The native history, reference frame, feedback error and OM protected output stay in place. The commands below build and verify an offline candidate.

## 转换 / Conversion

在装有 ONNX 和 NumPy 的开发环境中，从 OM 根目录运行。使用固定版本的 G1 MotionBricks 模型，输出路径应为新文件。转换器展开 LayerNorm，并检查四个末端位置分支。它从完整的旋转矩阵堆栈按关节取值，避免 TensorRT 8.5 在八帧输入中混用不同肢体的旋转。原始权重、掩码和时间顺序保持不变。

Run from the OM root in a development environment with ONNX and NumPy. Supply the pinned G1 MotionBricks model and a new output path. The converter expands LayerNorm and checks all four endpoint branches. Each branch gathers its joint from the complete rotation stack to avoid mixing limb rotations across the eight input frames on TensorRT 8.5. Weights, masks and frame order stay unchanged.

```bash
python -m scripts.convert_anchor_planner "$ORIGINAL_PLANNER_ONNX" "$COMPATIBLE_PLANNER_ONNX"
```

## 机载离线验收 / Offline target verification

共享 GPU 模式将策略和规划放在同一进程的两个线程中，WBC 使用高优先级流。两个线程各自管理推理缓冲区和执行上下文。规划请求通过独立的本地通道异步传递。保留 OM 的反馈时限和保护桥。下方命令中将构建列表改为 `shared comparison`，将策略程序改为 `"$out/om_anchor_policy_trt"`，并以 `--shared` 替换 `--planner-trt`。在独立目录中执行，避免覆盖在用引擎和程序。

Shared GPU mode runs the policy and planner on two threads in one process. The WBC uses high-priority streams. Each thread owns its execution contexts and inference buffers. A separate local channel carries asynchronous planning requests. OM feedback deadlines and the protected bridge remain in effect. In the commands below, build `shared comparison`, select `"$out/om_anchor_policy_trt"`, and replace `--planner-trt` with `--shared`. Use a separate directory to preserve active engines and executables.

在控制已停止的 JP5 设备上使用独立的 Anchor 安装目录。将转换文件复制到设备。以下变量分别指向候选 Anchor 仓库、该目录绑定的反馈配置、设备上的转换文件和新的候选清单。沿用 Anchor 安装所用的 Python 和 C++ 编译环境。设备需要 CUDA、TensorRT 8.5 开发库和 trtexec。

Use a separate Anchor installation on an idle JP5 target. Copy the converted model to the device. Set the paths below to the candidate Anchor checkout, its bound feedback YAML, the transferred model and a new candidate manifest. Use the Python and C++ environments prepared for Anchor, with CUDA, TensorRT 8.5 development libraries and trtexec available.

```bash
set -e
out="$ANCHOR_ROOT/deploy/target/release"
python -m scripts.build_anchor_trt "$ANCHOR_ROOT" "$out" engines --planner-onnx "$COMPATIBLE_PLANNER_ONNX"
for target in policy planner comparison; do
    python -m scripts.build_anchor_trt "$ANCHOR_ROOT" "$out" "$target"
done
python -m scripts.configure_anchor1 --root "$ANCHOR_ROOT" --binary "$out/anchor_offline_policy" \
    --bound-config "$BOUND_YAML" --planner-trt --output "$CANDIDATE_JSON"
OM_ANCHOR_CONFIG="$CANDIDATE_JSON" python -m tests.anchor1.planner_stress
```

上述配置沿用已构建的 CPU 策略程序 `anchor_offline_policy`，只将 MotionBricks 放到 GPU。若要对比两者共用 GPU 的推理路径，将 `--binary` 改为 `"$out/om_anchor_policy_trt"`，另选新的清单路径。两个进程共用同一块 GPU 时，规划可能拖慢控制。检查压力报告中有规划请求和无规划请求两组的 `over_20_ms`、`p95_ms` 和 `max_ms`，同时检查 40 毫秒推理时限。

The example uses the existing CPU policy executable `anchor_offline_policy` and runs MotionBricks on the GPU. To compare both processes on the same GPU, set `--binary` to `"$out/om_anchor_policy_trt"` and choose a new manifest path. Planning can delay control when both processes share the GPU. Compare `over_20_ms`, `p95_ms` and `max_ms` for ticks with and without a pending request, and check the 40 ms inference deadline.

配置时检查 155 组规划输入、策略时序以及隔离保护桥。启用 GPU 策略时还会检查固定和实时编码的 token 及两种反馈源。轨迹原始值和处理值的最大绝对误差上限均为 0.001，足部接触预测为 0.01。压力测试使用合成关节反馈，覆盖连续移动、转向和松键。切换服务与现场运动验证另行进行。

Configuration checks 155 planner cases, policy timing and an isolated protected sink. GPU policy checks also cover fixed and freshly encoded tokens and both feedback sources. The maximum absolute error limits are 0.001 for both raw and processed trajectories and 0.01 for foot contacts. The stress test uses synthetic joint feedback for continuous movement, turns and release. Service activation and physical motion tests are separate steps.

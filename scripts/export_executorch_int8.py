"""
scripts/export_executorch_int8.py
STARFORGE HW-1: Production Arm ExecuTorch INT8 Quantization & XNNPACK Lowering
Mirrors the exact verified pipeline from F:/HACKATHONS/ARM/scripts/export_quantized_executorch.py
(PT2E Dynamic INT8 + Per-Channel Weights + XNNPACK transform_passes for Raspberry Pi 5).

Run on Raspberry Pi 5 (Linux ARM64) or a matching ExecuTorch 1.5.1 venv (torchao>=0.18,<0.19):
  python scripts/export_executorch_int8.py --num-classes 4 --img-size 256
  python scripts/export_executorch_int8.py --weights models/rover_nav.pth --calib-dir data/calib
"""

import argparse
import sys
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import torch
import torchvision.models as models
from torchvision import transforms
from PIL import Image


def load_fp32_model(num_classes: int, weights_path: str | None) -> torch.nn.Module:
    if weights_path:
        ckpt_p = Path(weights_path)
        if not ckpt_p.exists():
            raise FileNotFoundError(f"Checkpoint not found: {ckpt_p}")
        model = models.mobilenet_v3_small(num_classes=num_classes)
        ckpt = torch.load(ckpt_p, map_location="cpu")
        if isinstance(ckpt, dict) and "model_state_dict" in ckpt:
            model.load_state_dict(ckpt["model_state_dict"])
        elif isinstance(ckpt, dict) and "state_dict" in ckpt:
            model.load_state_dict(ckpt["state_dict"])
        else:
            model.load_state_dict(ckpt)
        fp32_mb = ckpt_p.stat().st_size / (1024 * 1024)
        print(f"    [+] Baseline FP32 Checkpoint : {ckpt_p.name} ({fp32_mb:.2f} MB)")
    else:
        model = models.mobilenet_v3_small(weights=models.MobileNet_V3_Small_Weights.DEFAULT)
        in_features = model.classifier[-1].in_features
        model.classifier[-1] = torch.nn.Linear(in_features, num_classes)
        print(f"    [+] Loaded pretrained MobileNetV3-Small backbone (head={num_classes} classes)")

    model.eval()
    return model


def export_quantized(model: torch.nn.Module, img_size: int, out_path: str, calib_dir: str | None) -> None:
    print("\n[*] Step 2: Capturing Computation Graph (torch.export, strict=False)...")
    example_input = torch.randn(1, 3, img_size, img_size)
    exported_program = torch.export.export(model, (example_input,), strict=False)
    print("    [✓] Graph captured successfully.")

    print("\n[*] Step 3: Applying PT2E INT8 Dynamic Quantization (Per-Channel + Dynamic)...")
    from torchao.quantization.pt2e.quantize_pt2e import prepare_pt2e, convert_pt2e
    from executorch.backends.xnnpack.quantizer.xnnpack_quantizer import (
        XNNPACKQuantizer,
        get_symmetric_quantization_config,
    )

    quantizer = XNNPACKQuantizer()
    quant_config = get_symmetric_quantization_config(is_per_channel=True, is_dynamic=True)
    quantizer.set_global(quant_config)

    try:
        prepared_model = prepare_pt2e(exported_program, quantizer)
    except Exception:
        prepared_model = prepare_pt2e(exported_program.module(), quantizer)

    # Calibrate with real course images if provided, otherwise run dummy forward pass
    runner = (
        prepared_model.module
        if hasattr(prepared_model, "module") and callable(getattr(prepared_model, "module"))
        else prepared_model
    )
    tf = transforms.Compose([
        transforms.Resize((img_size, img_size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    calib_images = []
    if calib_dir and Path(calib_dir).exists():
        p = Path(calib_dir)
        calib_images = sorted(list(p.glob("*.jpg")) + list(p.glob("*.png")))

    with torch.no_grad():
        if calib_images:
            print(f"    [+] Calibrating on {len(calib_images)} images from {calib_dir}...")
            for img_p in calib_images:
                img = Image.open(img_p).convert("RGB")
                runner(tf(img).unsqueeze(0))
        else:
            print("    [+] No calibration dir provided; running synthetic forward pass...")
            runner(example_input)

    print("    [+] Converting to INT8 quantized graph...")
    quantized_model = convert_pt2e(prepared_model)
    print("    [✓] PT2E INT8 Quantization complete!")

    print("\n[*] Step 4: Lowering to ExecuTorch (Arm Cortex-A / XNNPACK Target)...")
    if not isinstance(quantized_model, torch.export.ExportedProgram):
        quantized_program = torch.export.export(quantized_model, (example_input,), strict=False)
    else:
        quantized_program = quantized_model

    from executorch.exir import to_edge_transform_and_lower
    from executorch.backends.xnnpack.partition.xnnpack_partitioner import XnnpackPartitioner
    from executorch.backends.xnnpack.utils.configs import get_transform_passes

    et_program = to_edge_transform_and_lower(
        quantized_program,
        partitioner=[XnnpackPartitioner()],
        transform_passes=get_transform_passes(),
    )

    pte_path = Path(out_path)
    pte_path.parent.mkdir(parents=True, exist_ok=True)
    execu_program = et_program.to_executorch()
    with open(pte_path, "wb") as f:
        f.write(execu_program.buffer)

    pte_mb = pte_path.stat().st_size / (1024 * 1024)
    print("\n" + "=" * 76)
    print(f" [✓] ExecuTorch Binary Generated : {pte_path} ({pte_mb:.2f} MB)")
    print(" [✓] Ready for Raspberry Pi 5 (Armv8.2-A NEON SIMD + SDOT)")
    print("=" * 76)


def main() -> None:
    parser = argparse.ArgumentParser(description="STARFORGE HW-1 ARM ExecuTorch INT8 Export")
    parser.add_argument("--num-classes", type=int, default=4, help="0=LEFT, 1=STRAIGHT, 2=RIGHT, 3=BLOCKED")
    parser.add_argument("--img-size", type=int, default=256, help="Square RGB input size (matches ARM 256)")
    parser.add_argument("--weights", default=None, help="Path to trained FP32 .pth/.pt checkpoint")
    parser.add_argument("--calib-dir", default=None, help="Optional folder of jpg/png calibration images")
    parser.add_argument("--out", default="models/rover_nav_int8.pte", help="Output .pte path")
    args = parser.parse_args()

    print("=" * 76)
    print(" [STARFORGE HW-1] ARM EXECUTORCH PT2E INT8 DYNAMIC QUANTIZATION")
    print("=" * 76)
    print("[*] Step 1: Loading PyTorch FP32 Model...")
    model = load_fp32_model(args.num_classes, args.weights)
    export_quantized(model, args.img_size, args.out, args.calib_dir)


if __name__ == "__main__":
    main()

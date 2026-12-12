"""
Advisory-only ExecuTorch (.pte) inference wrapper for Raspberry Pi 5 (V2 optional).
Never overrides W/A/S/D motor control or touches the 20 Hz command loop.
"""

import time
import cv2
import numpy as np

LABELS = ["LEFT", "STRAIGHT", "RIGHT", "NO SAFE SUGGESTION"]


class EdgeAIAdvisor:
    """Runs an XNNPACK-lowered ExecuTorch .pte model on local Pi frames (advisory only)."""

    def __init__(self, pte_path: str, img_size: int = 256, min_conf: float = 0.60):
        from executorch.runtime import Runtime
        self.img_size = img_size
        self.min_conf = min_conf
        self.runtime = Runtime.get()
        self.program = self.runtime.load_program(pte_path)
        self.method = self.program.load_method("forward")

    def preprocess(self, frame_bgr: np.ndarray) -> np.ndarray:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        resized = cv2.resize(rgb, (self.img_size, self.img_size))
        arr = resized.astype(np.float32) / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        norm = (arr - mean) / std
        return np.transpose(norm, (2, 0, 1))[np.newaxis, ...]

    def predict(self, frame_bgr: np.ndarray) -> dict:
        import torch
        t0 = time.perf_counter()
        inp = torch.from_numpy(self.preprocess(frame_bgr))
        outputs = self.method.execute([inp])
        logits = outputs[0].squeeze(0)
        probs = torch.softmax(logits, dim=0)
        conf, idx = torch.max(probs, dim=0)
        latency_ms = (time.perf_counter() - t0) * 1000.0
        conf_val = float(conf.item())
        idx_val = int(idx.item())
        label = LABELS[idx_val] if (conf_val >= self.min_conf and idx_val < len(LABELS)) else "NO SAFE SUGGESTION"
        return {
            "suggestion": label,
            "confidence": round(conf_val, 3),
            "latency_ms": round(latency_ms, 2),
        }

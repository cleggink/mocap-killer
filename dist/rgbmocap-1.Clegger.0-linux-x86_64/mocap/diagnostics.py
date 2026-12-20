from __future__ import annotations

import platform


def collect() -> dict:
    """Hardware summary for Help > Check System.

    torch's ``cuda.*`` API is HIP on ROCm, where ``get_device_capability()`` returns
    the gfx number (12.0 for gfx1200) as if it were an NVIDIA compute capability, so
    the runtime is named explicitly and the arch comes from ``gcnArchName`` instead.
    """
    import psutil
    result = {"platform": platform.platform(), "python": platform.python_version(),
              "ram_gib": round(psutil.virtual_memory().total / 1024**3, 1),
              "backend": None, "gpu_available": False}
    try:
        import torch
        result["torch"] = torch.__version__
        hip = torch.version.hip
        result["backend"] = "HIP" if hip else "CUDA" if torch.version.cuda else None
        result["runtime"] = hip or torch.version.cuda
        result["gpu_available"] = torch.cuda.is_available()
        if result["gpu_available"]:
            properties = torch.cuda.get_device_properties(0)
            result["gpu"] = properties.name
            result["vram_gib"] = round(properties.total_memory / 1024**3, 1)
            if hip:
                result["gpu_arch"] = properties.gcnArchName
            else:
                result["compute_capability"] = list(torch.cuda.get_device_capability(0))
            x = torch.arange(4096, device="cuda", dtype=torch.float32).reshape(64, 64)
            result["gpu_matmul_verified"] = (x @ x.T).sum().item() > 0
    except Exception as error:
        result["error"] = str(error)
    return result

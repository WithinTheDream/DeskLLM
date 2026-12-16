"""Phase 1 Proof-of-Concept CLI: Local offline inference + latency/RAM telemetry."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.config import Settings
from app.schemas.inference import ChatMessage, InferenceConfig
from app.services.inference.llama_cpp_server import LlamaCppServerProvider
from app.services.inference.registry import ModelRegistry
from app.services.monitoring.hardware import collect_hardware_profile


def main() -> int:
    settings = Settings.from_env()
    parser = argparse.ArgumentParser(
        description="LocalMind AI — Phase 1 Local Inference Proof of Concept"
    )
    parser.add_argument("--model", type=Path, required=True, help="Path to local .gguf model file.")
    parser.add_argument(
        "--base-checkpoint",
        type=str,
        default="Qwen/Qwen3-1.7B",
        help="Original upstream model identifier for reproducibility metadata.",
    )
    parser.add_argument(
        "--prompt",
        type=str,
        default="Jelaskan secara singkat apa itu kuantisasi model pada Large Language Model.",
        help="Prompt to run locally.",
    )
    parser.add_argument("--threads", type=int, default=settings.default_threads)
    parser.add_argument("--ctx-size", type=int, default=settings.default_ctx_size)
    parser.add_argument("--max-tokens", type=int, default=settings.default_max_tokens)
    parser.add_argument("--temperature", type=float, default=settings.default_temperature)
    parser.add_argument("--seed", type=int, default=settings.default_seed)
    parser.add_argument("--gpu-layers", type=int, default=settings.default_gpu_layers)
    parser.add_argument(
        "--skip-warmup",
        action="store_true",
        help="Skip the warm-up request (useful to inspect cold-start latency).",
    )
    parser.add_argument(
        "--llama-bin",
        type=Path,
        default=settings.llama_server_bin,
        help="Path to llama-server binary.",
    )
    parser.add_argument(
        "--save",
        type=Path,
        default=None,
        help="Path to save raw JSON telemetry output (default: research/results/raw/poc_<ts>.json).",
    )
    args = parser.parse_args()

    model_path = args.model if args.model.is_absolute() else (REPO_ROOT / args.model)
    registry = ModelRegistry(settings.models_dir / "registry.json")

    print(f"[1/4] Verifying and registering GGUF model: {model_path.name} ...")
    model_spec = registry.register_gguf(model_path, base_checkpoint=args.base_checkpoint)
    print(
        f"      Registered '{model_spec.model_id}' | Quant={model_spec.quantization} "
        f"| Size={model_spec.file_size_bytes / (1024**3):.2f} GB | SHA256={model_spec.sha256[:12]}..."
    )

    config = InferenceConfig(
        ctx_size=args.ctx_size,
        max_tokens=args.max_tokens,
        temperature=args.temperature,
        seed=args.seed,
        threads=args.threads,
        gpu_layers=args.gpu_layers,
        disable_thinking=settings.disable_thinking,
    )

    hw_profile = collect_hardware_profile(REPO_ROOT)

    provider = LlamaCppServerProvider(
        binary_path=args.llama_bin,
        host=settings.llama_host,
        port=settings.llama_port,
    )

    with provider:
        print(f"[2/4] Starting local llama-server (CPU threads={config.threads}, GPU layers={config.gpu_layers})...")
        load_ms = provider.load_model(model_spec, config)
        print(f"      Model loaded in {load_ms:.1f} ms (PID={provider.process_pid})")

        if not args.skip_warmup:
            print("[3/4] Running warm-up generation...")
            provider.generate(
                [ChatMessage(role="user", content="Halo, jawab singkat: siap.")],
                config.model_copy(update={"max_tokens": 16}),
                stream=False,
                monitor_resources=False,
            )

        print(f"[4/4] Running measured local inference:\nPrompt: {args.prompt}\n--- Response ---")
        messages = [
            ChatMessage(
                role="system",
                content="Anda adalah asisten AI lokal yang akurat, ringkas, dan menggunakan Bahasa Indonesia yang jelas.",
            ),
            ChatMessage(role="user", content=args.prompt),
        ]
        result = provider.generate(
            messages,
            config,
            stream=True,
            on_token=lambda tok: print(tok, end="", flush=True),
            monitor_resources=True,
        )
        print("\n--- End Response ---")

    t = result.timings
    r = result.resources
    print("\n=== Measured Telemetry ===")
    print(f"Model Load Time   : {t.model_load_ms} ms")
    print(f"TTFT              : {t.ttft_ms} ms")
    print(f"Prompt Speed      : {t.prompt_tps} tok/s ({t.prompt_tokens} tokens in {t.prompt_ms} ms)")
    print(f"Generation Speed  : {t.generation_tps} tok/s ({t.completion_tokens} tokens in {t.generation_ms} ms)")
    print(f"Total Response    : {t.total_ms} ms")
    if r is not None:
        print(f"Inference Peak RAM: {r.inference_rss_peak_mb} MB (mean {r.inference_rss_mean_mb} MB)")
        print(f"Backend Peak RAM  : {r.backend_rss_peak_mb} MB")
        print(f"System Peak RAM   : {r.system_ram_peak_mb} MB")
        print(f"System CPU Mean   : {r.system_cpu_mean_percent}%")

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = args.save or (REPO_ROOT / "research" / "results" / "raw" / f"poc_{model_spec.model_id}_{ts}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "run_type": "phase1_poc",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hardware": hw_profile.model_dump(),
        "model": model_spec.model_dump(),
        "prompt": args.prompt,
        "result": result.model_dump(),
    }
    out_path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved raw POC telemetry to: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Phase 1 unit tests for hardware profiling, resource telemetry, model registry, and llama-server client."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.schemas.inference import ChatMessage, InferenceConfig, ModelSpec
from app.services.inference.llama_cpp_server import LlamaCppServerProvider
from app.services.inference.registry import (
    ModelRegistry,
    infer_quantization_from_name,
    verify_gguf_header,
)
from app.services.monitoring.hardware import collect_hardware_profile
from app.services.monitoring.resource_monitor import ResourceMonitor


def test_hardware_profile_captures_real_host_specs(tmp_path: Path) -> None:
    profile = collect_hardware_profile(tmp_path)
    assert profile.cpu_physical_cores >= 1
    assert profile.cpu_logical_threads >= profile.cpu_physical_cores
    assert profile.ram_total_gb > 0
    assert profile.ram_available_gb > 0
    assert profile.workspace_disk.total_gb > 0
    assert profile.python_version.startswith("3.")


def test_resource_monitor_samples_backend_and_target_process() -> None:
    monitor = ResourceMonitor(inference_pid=os.getpid(), interval_s=0.05, poll_gpu=False)
    with monitor:
        time.sleep(0.15)
    summary = monitor.summarize()
    assert summary.sample_count >= 2
    assert summary.duration_ms >= 100.0
    assert summary.backend_rss_peak_mb > 0
    assert summary.inference_rss_peak_mb is not None and summary.inference_rss_peak_mb > 0
    assert summary.system_ram_peak_mb > 0


def test_resource_monitor_does_not_double_count_inference_child_process() -> None:
    import subprocess

    # Spawn a lightweight child Python process that allocates ~30 MB to verify separation.
    child = subprocess.Popen(
        [sys.executable, "-c", "buf = bytearray(35 * 1024 * 1024); import time; time.sleep(2)"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        time.sleep(0.35)
        monitor = ResourceMonitor(inference_pid=child.pid, interval_s=0.05, poll_gpu=False)
        with monitor:
            time.sleep(0.2)
        summary = monitor.summarize()
        assert summary.inference_rss_peak_mb is not None
        assert summary.inference_rss_peak_mb >= 30.0
        # Compare backend RSS with vs without excluding child: backend should not absorb the child's allocation.
        import psutil

        backend_own_mb = psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
        assert abs(summary.backend_rss_peak_mb - backend_own_mb) < 20.0
    finally:
        child.terminate()
        child.wait(timeout=5)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("Qwen3-1.7B-F16.gguf", "F16"),
        ("Qwen3-1.7B-Q8_0.gguf", "Q8_0"),
        ("Qwen3-1.7B-Q5_K_M.gguf", "Q5_K_M"),
        ("qwen3-1.7b-q4_k_m.gguf", "Q4_K_M"),
        ("custom-model.gguf", "OTHER"),
    ],
)
def test_quantization_name_inference(filename: str, expected: str) -> None:
    assert infer_quantization_from_name(filename) == expected


def test_model_registry_validates_gguf_and_detects_tampering(tmp_path: Path) -> None:
    gguf_file = tmp_path / "Qwen3-1.7B-Q4_K_M.gguf"
    gguf_file.write_bytes(b"GGUF\x03\x00\x00\x00mock-weights-payload")

    bad_file = tmp_path / "not_a_model.gguf"
    bad_file.write_bytes(b"NOT_GGUF_DATA")

    assert verify_gguf_header(gguf_file) is True
    assert verify_gguf_header(bad_file) is False

    registry = ModelRegistry(tmp_path / "registry.json")
    with pytest.raises(ValueError, match="GGUF magic header"):
        registry.register_gguf(bad_file, base_checkpoint="Qwen/Qwen3-1.7B")

    spec = registry.register_gguf(gguf_file, base_checkpoint="Qwen/Qwen3-1.7B")
    assert spec.quantization == "Q4_K_M"
    assert spec.file_size_bytes == gguf_file.stat().st_size
    assert registry.verify_model_integrity(spec.model_id) is True

    # Tamper with file and confirm SHA-256 verification fails.
    gguf_file.write_bytes(b"GGUF\x03\x00\x00\x00corrupted-payload")
    assert registry.verify_model_integrity(spec.model_id) is False


def test_llama_server_command_flags_and_missing_binary(tmp_path: Path) -> None:
    provider = LlamaCppServerProvider(binary_path=tmp_path / "missing-llama-server.exe")
    fake_gguf = tmp_path / "qwen3-1.7b-q4_k_m.gguf"
    fake_gguf.write_bytes(b"GGUF\x03\x00\x00\x00")
    model = ModelSpec(
        model_id="qwen3-1.7b-q4_k_m",
        display_name="Qwen3 1.7B Q4_K_M",
        base_checkpoint="Qwen/Qwen3-1.7B",
        quantization="Q4_K_M",
        file_path=str(fake_gguf),
        file_size_bytes=8,
        sha256="abc",
    )
    cfg = InferenceConfig(threads=6, gpu_layers=0, ctx_size=4096, seed=42, use_mmap=False)
    cmd = provider._build_command(Path("llama-server.exe"), model, cfg)
    assert "--host" in cmd and "127.0.0.1" in cmd
    assert "-ngl" in cmd and "0" in cmd
    assert "-t" in cmd and "6" in cmd
    assert "--no-mmap" in cmd


class _FakeLlamaHandler(BaseHTTPRequestHandler):
    """Local HTTP test double mimicking llama-server's OpenAI-compatible SSE + timings API."""

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        assert body.get("chat_template_kwargs") == {"enable_thinking": False}

        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            events = [
                {"choices": [{"delta": {"content": "Halo "}, "finish_reason": None}]},
                {
                    "choices": [{"delta": {"content": "dunia!"}, "finish_reason": "stop"}],
                    "timings": {
                        "prompt_n": 20,
                        "prompt_ms": 50.0,
                        "prompt_per_second": 400.0,
                        "predicted_n": 2,
                        "predicted_ms": 80.0,
                        "predicted_per_second": 25.0,
                    },
                },
            ]
            for ev in events:
                self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode("utf-8"))
                self.wfile.flush()
                time.sleep(0.02)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        else:
            payload = {
                "choices": [
                    {"message": {"role": "assistant", "content": "Halo dunia!"}, "finish_reason": "stop"}
                ],
                "timings": {
                    "prompt_n": 20,
                    "prompt_ms": 40.0,
                    "prompt_per_sec": 500.0,
                    "predicted_n": 2,
                    "predicted_ms": 60.0,
                    "predicted_per_sec": 33.33,
                },
            }
            encoded = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)


def test_llama_server_streaming_and_non_streaming_telemetry_parsing() -> None:
    server = HTTPServer(("127.0.0.1", 0), _FakeLlamaHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        provider = LlamaCppServerProvider(host="127.0.0.1", port=port)
        provider._active_model = ModelSpec(
            model_id="test-model",
            display_name="Test",
            base_checkpoint="Test/Model",
            quantization="Q4_K_M",
            file_path="test.gguf",
            file_size_bytes=123,
            sha256="deadbeef",
        )
        provider._last_load_ms = 500.0
        cfg = InferenceConfig(disable_thinking=True, gpu_layers=0)

        streamed_tokens: list[str] = []
        res_stream = provider.generate(
            [ChatMessage(role="user", content="Tes")],
            cfg,
            stream=True,
            on_token=streamed_tokens.append,
            monitor_resources=True,
        )
        assert res_stream.text == "Halo dunia!"
        assert streamed_tokens == ["Halo ", "dunia!"]
        assert res_stream.timings.ttft_ms is not None and res_stream.timings.ttft_ms >= 0
        assert res_stream.timings.prompt_tokens == 20
        assert res_stream.timings.completion_tokens == 2
        assert res_stream.timings.generation_tps == 25.0
        assert res_stream.timings.model_load_ms == 500.0
        assert res_stream.resources is not None and res_stream.resources.sample_count >= 1

        res_sync = provider.generate(
            [ChatMessage(role="user", content="Tes")],
            cfg,
            stream=False,
            monitor_resources=False,
        )
        assert res_sync.text == "Halo dunia!"
        assert res_sync.timings.generation_tps == 33.33
        assert res_sync.timings.ttft_ms is None
    finally:
        server.shutdown()
        server.server_close()

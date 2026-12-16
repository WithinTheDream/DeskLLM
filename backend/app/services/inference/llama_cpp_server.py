"""Local llama.cpp inference provider backed by a managed llama-server subprocess."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Optional

import httpx

from app.schemas.inference import (
    ChatMessage,
    GenerationResult,
    InferenceConfig,
    InferenceTimings,
    ModelSpec,
)
from app.services.inference.base import BaseInferenceProvider, InferenceError
from app.services.monitoring.resource_monitor import ResourceMonitor


class LlamaCppServerProvider(BaseInferenceProvider):
    """Runs official prebuilt llama-server on 127.0.0.1 with strict process & timing telemetry."""

    def __init__(
        self,
        binary_path: Optional[Path] = None,
        host: str = "127.0.0.1",
        port: int = 8081,
        startup_timeout_s: float = 120.0,
        request_timeout_s: float = 600.0,
    ) -> None:
        self._binary_path = binary_path
        self._host = host
        self._port = port
        self._startup_timeout_s = startup_timeout_s
        self._request_timeout_s = request_timeout_s

        self._process: Optional[subprocess.Popen[str]] = None
        self._active_model: Optional[ModelSpec] = None
        self._active_config: Optional[InferenceConfig] = None
        self._last_load_ms: Optional[float] = None
        self._engine_version: Optional[str] = None
        self._stderr_lines: list[str] = []

    @property
    def engine_name(self) -> str:
        return "llama.cpp-server"

    @property
    def base_url(self) -> str:
        return f"http://{self._host}:{self._port}"

    @property
    def is_loaded(self) -> bool:
        return (
            self._process is not None
            and self._process.poll() is None
            and self._active_model is not None
        )

    @property
    def active_model(self) -> Optional[ModelSpec]:
        return self._active_model

    @property
    def process_pid(self) -> Optional[int]:
        if self._process is not None and self._process.poll() is None:
            return self._process.pid
        return None

    def resolve_binary(self) -> Path:
        """Locate llama-server executable from configured path or system PATH."""
        if self._binary_path is not None and self._binary_path.is_file():
            return self._binary_path
        found = shutil.which("llama-server") or shutil.which("llama-server.exe")
        if found:
            return Path(found)
        raise FileNotFoundError(
            f"llama-server executable not found at '{self._binary_path}' or on system PATH. "
            "Install official llama.cpp prebuilt binaries into tools/llama.cpp/."
        )

    def get_engine_version(self) -> Optional[str]:
        if self._engine_version is not None:
            return self._engine_version
        try:
            binary = self.resolve_binary()
            completed = subprocess.run(
                [str(binary), "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            output = (completed.stdout or completed.stderr).strip()
            first_line = output.splitlines()[0] if output else None
            self._engine_version = first_line
            return first_line
        except (OSError, FileNotFoundError, subprocess.SubprocessError):
            return None

    def _build_command(self, binary: Path, model: ModelSpec, config: InferenceConfig) -> list[str]:
        cmd = [
            str(binary),
            "-m",
            str(Path(model.file_path).resolve()),
            "--host",
            self._host,
            "--port",
            str(self._port),
            "-c",
            str(config.ctx_size),
            "-t",
            str(config.threads),
            "-ngl",
            str(config.gpu_layers),
            "--seed",
            str(config.seed),
            "--metrics",
        ]
        if not config.use_mmap:
            cmd.append("--no-mmap")
        return cmd

    def _wait_until_ready(self) -> None:
        deadline = time.perf_counter() + self._startup_timeout_s
        with httpx.Client(timeout=2.0, trust_env=False) as client:
            while time.perf_counter() < deadline:
                if self._process is not None and self._process.poll() is not None:
                    stderr_output = ""
                    if self._process.stderr is not None:
                        stderr_output = self._process.stderr.read()[-1500:]
                    raise InferenceError(
                        f"llama-server exited prematurely (code {self._process.returncode}). "
                        f"Stderr tail:\n{stderr_output}"
                    )
                try:
                    resp = client.get(f"{self.base_url}/health")
                    if resp.status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(0.15)
        self.unload_model()
        raise InferenceError(
            f"Timed out after {self._startup_timeout_s:.0f}s waiting for llama-server /health."
        )

    def load_model(self, model: ModelSpec, config: InferenceConfig) -> float:
        """Start llama-server with the given GGUF model and return load time in ms."""
        model_path = Path(model.file_path)
        if not model_path.is_file():
            raise FileNotFoundError(f"Model file does not exist: {model_path}")

        self.unload_model()
        binary = self.resolve_binary()
        cmd = self._build_command(binary, model, config)

        t0 = time.perf_counter()
        self._process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        self._wait_until_ready()
        load_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        self._active_model = model
        self._active_config = config
        self._last_load_ms = load_ms
        return load_ms

    def unload_model(self) -> None:
        """Terminate llama-server subprocess cleanly so all model RAM/VRAM is released."""
        if self._process is not None:
            if self._process.poll() is None:
                self._process.terminate()
                try:
                    self._process.wait(timeout=10.0)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait(timeout=5.0)
            if self._process.stderr is not None:
                self._process.stderr.close()
        self._process = None
        self._active_model = None
        self._active_config = None

    def _build_request_payload(
        self,
        messages: list[ChatMessage],
        config: InferenceConfig,
        stream: bool,
    ) -> dict:
        payload: dict = {
            "messages": [m.model_dump() for m in messages],
            "max_tokens": config.max_tokens,
            "temperature": config.temperature,
            "top_p": config.top_p,
            "seed": config.seed,
            "stream": stream,
            "timings_per_token": True,
        }
        if stream:
            payload["stream_options"] = {"include_usage": True}
        if config.disable_thinking:
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        return payload

    def _execute_request(
        self,
        messages: list[ChatMessage],
        config: InferenceConfig,
        *,
        stream: bool,
        on_token: Optional[Callable[[str], None]],
    ) -> tuple[str, Optional[str], InferenceTimings]:
        payload = self._build_request_payload(messages, config, stream=stream)
        endpoint = f"{self.base_url}/v1/chat/completions"

        t_start = time.perf_counter()
        first_token_t: Optional[float] = None
        chunks: list[str] = []
        finish_reason: Optional[str] = None
        raw_timings: dict = {}
        raw_usage: dict = {}

        # trust_env=False guarantees localhost requests never route through external HTTP proxies.
        with httpx.Client(timeout=self._request_timeout_s, trust_env=False) as client:
            if stream:
                with client.stream("POST", endpoint, json=payload) as response:
                    if response.status_code != 200:
                        body = response.read().decode("utf-8", errors="ignore")
                        raise InferenceError(
                            f"llama-server returned HTTP {response.status_code}: {body[:500]}"
                        )
                    for line in response.iter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[len("data:") :].strip()
                        if data_str == "[DONE]":
                            break
                        event = json.loads(data_str)
                        if "timings" in event and isinstance(event["timings"], dict):
                            raw_timings = event["timings"]
                        if "usage" in event and isinstance(event["usage"], dict):
                            raw_usage = event["usage"]
                        choices = event.get("choices") or []
                        if choices:
                            delta = choices[0].get("delta") or {}
                            token = delta.get("content")
                            if token:
                                if first_token_t is None:
                                    first_token_t = time.perf_counter()
                                chunks.append(token)
                                if on_token is not None:
                                    on_token(token)
                            if choices[0].get("finish_reason"):
                                finish_reason = choices[0]["finish_reason"]
            else:
                response = client.post(endpoint, json=payload)
                if response.status_code != 200:
                    raise InferenceError(
                        f"llama-server returned HTTP {response.status_code}: {response.text[:500]}"
                    )
                data = response.json()
                raw_timings = data.get("timings") or {}
                raw_usage = data.get("usage") or {}
                choices = data.get("choices") or []
                if choices:
                    msg = choices[0].get("message") or {}
                    chunks.append(msg.get("content") or "")
                    finish_reason = choices[0].get("finish_reason")

        total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        ttft_ms = (
            round((first_token_t - t_start) * 1000.0, 2) if first_token_t is not None else None
        )

        prompt_tokens = int(raw_timings.get("prompt_n") or raw_usage.get("prompt_tokens") or 0)
        completion_tokens = int(
            raw_timings.get("predicted_n") or raw_usage.get("completion_tokens") or 0
        )
        prompt_ms = (
            round(float(raw_timings["prompt_ms"]), 2)
            if raw_timings.get("prompt_ms") is not None
            else None
        )
        gen_ms = (
            round(float(raw_timings["predicted_ms"]), 2)
            if raw_timings.get("predicted_ms") is not None
            else None
        )
        prompt_tps = (
            round(float(raw_timings["prompt_per_second"]), 2)
            if raw_timings.get("prompt_per_second") is not None
            else (
                round(float(raw_timings["prompt_per_sec"]), 2)
                if raw_timings.get("prompt_per_sec") is not None
                else None
            )
        )
        gen_tps = (
            round(float(raw_timings["predicted_per_second"]), 2)
            if raw_timings.get("predicted_per_second") is not None
            else (
                round(float(raw_timings["predicted_per_sec"]), 2)
                if raw_timings.get("predicted_per_sec") is not None
                else None
            )
        )

        timings = InferenceTimings(
            model_load_ms=self._last_load_ms,
            ttft_ms=ttft_ms,
            prompt_ms=prompt_ms,
            prompt_tokens=prompt_tokens,
            prompt_tps=prompt_tps,
            generation_ms=gen_ms,
            completion_tokens=completion_tokens,
            generation_tps=gen_tps,
            total_ms=total_ms,
        )
        return "".join(chunks), finish_reason, timings

    def generate(
        self,
        messages: list[ChatMessage],
        config: InferenceConfig,
        *,
        stream: bool = True,
        on_token: Optional[Callable[[str], None]] = None,
        monitor_resources: bool = True,
    ) -> GenerationResult:
        if not self._active_model:
            raise InferenceError("No model is currently loaded. Call load_model() first.")

        resource_summary = None
        if monitor_resources:
            monitor = ResourceMonitor(
                inference_pid=self.process_pid,
                interval_s=0.1,
                poll_gpu=(config.gpu_layers > 0),
            )
            monitor.start()
            try:
                text, finish_reason, timings = self._execute_request(
                    messages, config, stream=stream, on_token=on_token
                )
            finally:
                resource_summary = monitor.stop()
        else:
            text, finish_reason, timings = self._execute_request(
                messages, config, stream=stream, on_token=on_token
            )

        return GenerationResult(
            text=text,
            finish_reason=finish_reason,
            model_id=self._active_model.model_id,
            quantization=self._active_model.quantization,
            engine_name=self.engine_name,
            engine_version=self.get_engine_version(),
            config=config,
            timings=timings,
            resources=resource_summary,
        )

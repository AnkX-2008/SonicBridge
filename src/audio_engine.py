import time
import threading
import numpy as np
import pyaudiowpatch as pyaudio


class DualAudioEngine:
    def __init__(self):
        self.p = pyaudio.PyAudio()
        self.running = False
        self.delay_ms = 140.0  # Default Bluetooth A2DP latency offset
        self._lock = threading.Lock()
        self.chunk_size = 1024

    def list_wasapi_outputs(self):
        """Returns valid stereo WASAPI playback devices, excluding HFP telephony endpoints."""
        wasapi_info = self.p.get_host_api_info_by_type(pyaudio.paWASAPI)
        devices = []
        for idx in range(wasapi_info["deviceCount"]):
            dev = self.p.get_device_info_by_host_api_device_index(wasapi_info["index"], idx)
            name = dev["name"]
            # Skip input-only devices, loopback mirrors, and low-rate Bluetooth HFP endpoints
            if dev["maxOutputChannels"] >= 2 and not dev.get("isLoopbackDevice", False):
                if "Hands-Free" not in name and "AG Audio" not in name:
                    devices.append({
                        "index": dev["index"],
                        "name": name,
                        "sample_rate": int(dev["defaultSampleRate"]),
                        "channels": 2
                    })
        return devices

    def get_loopback_device(self, target_substring="CABLE Input"):
        """Finds the WASAPI loopback capture endpoint corresponding to the virtual cable."""
        for loopback in self.p.get_loopback_device_info_generator():
            if target_substring.lower() in loopback["name"].lower():
                return loopback
        raise RuntimeError(f"Loopback endpoint matching '{target_substring}' not found.")

    def set_delay_ms(self, ms: float):
        with self._lock:
            self.delay_ms = max(0.0, min(500.0, float(ms)))

    @staticmethod
    def _resample_stereo(frames: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
        """Fast per-block linear interpolation for sample-rate mismatches (e.g., 48kHz -> 44.1kHz)."""
        if src_rate == dst_rate or len(frames) == 0:
            return frames
        src_len = frames.shape[0]
        dst_len = int(round(src_len * (dst_rate / src_rate)))
        x_old = np.linspace(0, 1, src_len, endpoint=False)
        x_new = np.linspace(0, 1, dst_len, endpoint=False)
        left = np.interp(x_new, x_old, frames[:, 0])
        right = np.interp(x_new, x_old, frames[:, 1])
        return np.column_stack((left, right)).astype(np.float32)

    def start_mirroring(self, virtual_cable_name: str, wired_idx: int, bt_idx: int):
        """Captures PCM audio from the virtual cable and routes to wired + Bluetooth outputs."""
        self.running = True
        loopback_dev = self.get_loopback_device(virtual_cable_name)
        wired_dev = self.p.get_device_info_by_index(wired_idx)
        bt_dev = self.p.get_device_info_by_index(bt_idx)

        src_rate = int(loopback_dev["defaultSampleRate"])
        wired_rate = int(wired_dev["defaultSampleRate"])
        bt_rate = int(bt_dev["defaultSampleRate"])

        # Pre-allocate 1-second ring buffer for wired delay compensation
        max_buffer_frames = wired_rate
        ring_buffer = np.zeros((max_buffer_frames, 2), dtype=np.float32)
        write_ptr = 0

        in_stream = self.p.open(
            format=pyaudio.paFloat32,
            channels=2,
            rate=src_rate,
            input=True,
            input_device_index=loopback_dev["index"],
            frames_per_buffer=self.chunk_size,
        )

        wired_stream = self.p.open(
            format=pyaudio.paFloat32,
            channels=2,
            rate=wired_rate,
            output=True,
            output_device_index=wired_idx,
            frames_per_buffer=self.chunk_size,
        )

        bt_stream = self.p.open(
            format=pyaudio.paFloat32,
            channels=2,
            rate=bt_rate,
            output=True,
            output_device_index=bt_idx,
            frames_per_buffer=self.chunk_size,
        )

        try:
            while self.running:
                raw_bytes = in_stream.read(self.chunk_size, exception_on_overflow=False)
                pcm = np.frombuffer(raw_bytes, dtype=np.float32).reshape(-1, 2)

                # 1. Feed Bluetooth immediately (no added delay)
                bt_pcm = self._resample_stereo(pcm, src_rate, bt_rate)
                bt_stream.write(bt_pcm.tobytes())

                # 2. Write wired stream into circular delay buffer & read delayed block
                wired_pcm = self._resample_stereo(pcm, src_rate, wired_rate)
                n_frames = wired_pcm.shape[0]

                with self._lock:
                    delay_samples = int((self.delay_ms / 1000.0) * wired_rate)

                # Write incoming frames into ring buffer
                indices = (write_ptr + np.arange(n_frames)) % max_buffer_frames
                ring_buffer[indices] = wired_pcm

                # Read delayed frames behind write_ptr
                read_indices = (write_ptr - delay_samples + np.arange(n_frames)) % max_buffer_frames
                delayed_out = ring_buffer[read_indices]
                write_ptr = (write_ptr + n_frames) % max_buffer_frames

                wired_stream.write(delayed_out.tobytes())
        finally:
            in_stream.stop_stream()
            in_stream.close()
            wired_stream.stop_stream()
            wired_stream.close()
            bt_stream.stop_stream()
            bt_stream.close()

    def stop(self):
        self.running = False
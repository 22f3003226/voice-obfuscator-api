import io
import os
import tempfile
import wave

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.main import app
from app.services.obfuscator import VoiceObfuscator

client = TestClient(app)


def _make_wav_bytes(duration_s: float = 1.0, sample_rate: int = 16000) -> bytes:
    # 440 Hz sine wave WAV in memory
    num_samples = int(duration_s * sample_rate)
    t = np.linspace(0, duration_s, num_samples, endpoint=False)
    samples = (np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)          # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


def _make_wav_file(duration_s: float = 1.0, sample_rate: int = 16000) -> str:
    fd, path = tempfile.mkstemp(suffix=".wav")
    with os.fdopen(fd, "wb") as fh:
        fh.write(_make_wav_bytes(duration_s, sample_rate))
    return path


class TestHealth:
    def test_health_status_200(self):
        response = client.get("/health")
        assert response.status_code == 200

    def test_health_body(self):
        response = client.get("/health")
        assert response.json() == {"status": "ok"}


class TestObfuscateEndpoint:

    def test_valid_wav_returns_200(self):
        wav_bytes = _make_wav_bytes()
        response = client.post(
            "/obfuscate",
            files={"file": ("call.wav", wav_bytes, "audio/wav")},
        )
        assert response.status_code == 200

    def test_valid_wav_content_type(self):
        wav_bytes = _make_wav_bytes()
        response = client.post(
            "/obfuscate",
            files={"file": ("call.wav", wav_bytes, "audio/wav")},
        )
        assert "audio/wav" in response.headers["content-type"]

    def test_valid_wav_response_not_empty(self):
        wav_bytes = _make_wav_bytes()
        response = client.post(
            "/obfuscate",
            files={"file": ("call.wav", wav_bytes, "audio/wav")},
        )
        assert len(response.content) > 0

    def test_valid_mp3_extension_accepted(self):
        wav_bytes = _make_wav_bytes()
        response = client.post(
            "/obfuscate",
            files={"file": ("call.mp3", wav_bytes, "audio/mpeg")},
        )
        assert response.status_code != 400 or "Unsupported file type" not in response.text

    def test_invalid_extension_returns_400(self):
        response = client.post(
            "/obfuscate",
            files={"file": ("notes.txt", b"not audio content", "text/plain")},
        )
        assert response.status_code == 400

    def test_invalid_extension_error_message(self):
        response = client.post(
            "/obfuscate",
            files={"file": ("image.png", b"\x89PNG", "image/png")},
        )
        assert "Unsupported file type" in response.json()["detail"]

    def test_empty_file_returns_400(self):
        response = client.post(
            "/obfuscate",
            files={"file": ("silence.wav", b"", "audio/wav")},
        )
        assert response.status_code == 400

    def test_output_differs_from_input(self):
        wav_bytes = _make_wav_bytes()
        response = client.post(
            "/obfuscate",
            files={"file": ("call.wav", wav_bytes, "audio/wav")},
        )
        assert response.status_code == 200
        assert response.content != wav_bytes

    def test_output_is_valid_wav(self):
        wav_bytes = _make_wav_bytes()
        response = client.post(
            "/obfuscate",
            files={"file": ("call.wav", wav_bytes, "audio/wav")},
        )
        assert response.status_code == 200
        buf = io.BytesIO(response.content)
        data, sr = sf.read(buf)
        assert sr > 0
        assert len(data) > 0


class TestVoiceObfuscator:

    @pytest.fixture(autouse=True)
    def obfuscator(self):
        self.svc = VoiceObfuscator(sample_rate=16000)

    def _sine(self, duration_s: float = 1.0, sr: int = 16000) -> np.ndarray:
        t = np.linspace(0, duration_s, int(duration_s * sr), endpoint=False)
        return (np.sin(2 * np.pi * 440 * t)).astype(np.float32)

    def test_pitch_shift_changes_audio(self):
        y = self._sine()
        shifted = self.svc._random_pitch_shift(y, sr=16000)
        assert not np.allclose(y, shifted, atol=1e-4)

    def test_time_stretch_changes_length_or_content(self):
        y = self._sine()
        stretched = self.svc._time_stretch(y)
        length_changed = len(stretched) != len(y)
        content_changed = not np.allclose(
            y[: min(len(y), len(stretched))],
            stretched[: min(len(y), len(stretched))],
            atol=1e-4,
        )
        assert length_changed or content_changed

    def test_noise_injection_changes_audio(self):
        y = self._sine()
        noisy = self.svc._add_noise(y, snr_db=30.0)
        assert not np.allclose(y, noisy, atol=1e-4)

    def test_bandpass_filter_output_same_length(self):
        y = self._sine()
        filtered = self.svc._apply_bandpass_filter(y, sr=16000)
        assert len(filtered) == len(y)

    def test_process_audio_returns_file(self):
        input_path = _make_wav_file()
        try:
            output_path = self.svc.process_audio(input_path)
            assert os.path.exists(output_path)
            assert os.path.getsize(output_path) > 0
        finally:
            if os.path.exists(input_path):
                os.remove(input_path)
            if "output_path" in dir() and os.path.exists(output_path):
                os.remove(output_path)

    def test_process_audio_output_differs(self):
        input_path = _make_wav_file()
        original_bytes = open(input_path, "rb").read()
        try:
            output_path = self.svc.process_audio(input_path)
            output_bytes = open(output_path, "rb").read()
            assert output_bytes != original_bytes
        finally:
            if os.path.exists(input_path):
                os.remove(input_path)
            if "output_path" in dir() and os.path.exists(output_path):
                os.remove(output_path)

    def test_process_audio_invalid_path_raises(self):
        with pytest.raises(ValueError):
            self.svc.process_audio("/nonexistent/path/to/audio.wav")

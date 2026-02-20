# 4-stage voice obfuscation pipeline: pitch shift → time stretch → noise inject → bandpass filter

import logging
import os
import random
import tempfile

import librosa
import numpy as np
import soundfile as sf
from scipy.signal import butter, lfilter

logger = logging.getLogger(__name__)


class VoiceObfuscator:
    ALLOWED_EXTENSIONS = {".wav", ".mp3"}

    def __init__(self, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        logger.info("VoiceObfuscator initialised with default sample_rate=%d", sample_rate)

    def _random_pitch_shift(self, y: np.ndarray, sr: int) -> np.ndarray:
        # randomised ±2–4 semitones — see Learning.md
        direction = random.choice([-1, 1])
        n_steps = direction * random.uniform(2.0, 4.0)
        logger.debug("Pitch shift: %.2f semitones", n_steps)
        return librosa.effects.pitch_shift(y, sr=sr, n_steps=n_steps)

    def _time_stretch(self, y: np.ndarray) -> np.ndarray:
        # randomised 0.9×–1.1× rate — see Learning.md
        rate = random.uniform(0.9, 1.1)
        logger.debug("Time stretch: rate=%.3f", rate)
        return librosa.effects.time_stretch(y, rate=rate)

    def _add_noise(self, y: np.ndarray, snr_db: float = 30.0) -> np.ndarray:
        # Gaussian noise at target SNR — see Learning.md
        signal_power = np.mean(y ** 2)
        if signal_power == 0:
            return y  # silence — nothing to add noise to
        noise_power = signal_power / (10 ** (snr_db / 10.0))
        noise = np.random.normal(0.0, np.sqrt(noise_power), y.shape)
        logger.debug("Noise injection: SNR=%.1f dB", snr_db)
        return (y + noise).astype(y.dtype)

    def _apply_bandpass_filter(
        self,
        y: np.ndarray,
        sr: int,
        lowcut: float = 80.0,
        highcut: float = 7600.0,
    ) -> np.ndarray:
        # Butterworth 4th-order 80–7600 Hz — see Learning.md
        nyquist = sr / 2.0
        low = lowcut / nyquist
        high = min(highcut / nyquist, 0.99)  # must be strictly < 1
        b, a = butter(4, [low, high], btype="band")
        filtered = lfilter(b, a, y)
        logger.debug("Bandpass filter: %.0f Hz – %.0f Hz", lowcut, highcut)
        return filtered.astype(y.dtype)

    def process_audio(self, input_path: str) -> str:
        # load → 4 stages → write temp WAV → return path; see Learning.md
        logger.info("Obfuscation pipeline start: %s", input_path)

        try:
            y, sr = librosa.load(input_path, sr=None, mono=True)
        except Exception as exc:
            raise ValueError(f"Cannot load audio file: {exc}") from exc

        logger.info(
            "Loaded: duration=%.2f s, sr=%d Hz, samples=%d",
            len(y) / sr,
            sr,
            len(y),
        )

        y = self._random_pitch_shift(y, sr)
        y = self._time_stretch(y)
        y = self._add_noise(y, snr_db=30.0)
        y = self._apply_bandpass_filter(y, sr)

        # write to a fresh temp file with no metadata
        output_fd, output_path = tempfile.mkstemp(suffix=".wav")
        os.close(output_fd)

        try:
            sf.write(output_path, y, sr, subtype="PCM_16")
        except Exception as exc:
            # Clean up the temp file if writing fails
            try:
                os.remove(output_path)
            except OSError:
                pass
            raise RuntimeError(f"Failed to write obfuscated audio: {exc}") from exc

        logger.info("Obfuscation pipeline complete: %s", output_path)
        return output_path

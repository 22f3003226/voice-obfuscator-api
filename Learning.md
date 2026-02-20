# Learning Notes — Voice Obfuscation API

---

## app/services/obfuscator.py

### Module purpose
`obfuscator.py` contains `VoiceObfuscator`, a class that runs a 4-stage audio transformation pipeline. Its goal is to make the audio unusable for voice cloning while keeping speech intelligible. It is the only place where audio is actually touched; everything else in the project is plumbing around it.

### `_random_pitch_shift` — obfuscator.py
Shifts pitch by a random amount between ±2 and ±4 semitones.

Why randomised: speaker verification models (d-vectors, x-vectors, ECAPA-TDNN) extract embeddings based on the fundamental frequency (F0) and vocal-tract length. Shifting pitch degrades cosine similarity between the original and obfuscated embeddings. The direction and magnitude are chosen randomly each call, so there is no fixed inverse — an attacker cannot simply "reverse" the transform.

Why ±2–4 semitones specifically: below 2 semitones the change is imperceptible and barely moves embeddings. Above 4 semitones speech begins to sound unnatural and vowel recognition degrades.

Implementation: `librosa.effects.pitch_shift(y, sr=sr, n_steps=n_steps)` works in the frequency domain via a phase vocoder — it changes pitch without changing duration.

### `_time_stretch` — obfuscator.py
Slightly alters speaking rate by a random factor between 0.9× and 1.1×.

Why: some speaker-diarisation and embedding models capture temporal cadence — inter-phoneme timing, rhythm, and speaking rate — as part of the voiceprint. Stretching or compressing time disrupts these temporal features.

Why 0.9–1.1 specifically: outside this range speech starts to sound distorted. Within it the human listener notices nothing, but the ML model sees a meaningfully different temporal pattern.

Implementation: `librosa.effects.time_stretch(y, rate=rate)` — rate > 1 speeds up (shortens), rate < 1 slows down (lengthens). The output array length changes proportionally.

### `_add_noise` — obfuscator.py
Injects Gaussian noise calibrated to approximately 30 dB Signal-to-Noise Ratio.

Why: at 30 dB SNR the added noise power is 1000× weaker than the signal power. This is below the threshold of human perception in most listening conditions, but it is enough to degrade cosine similarity of speaker embeddings extracted by off-the-shelf models (Resemblyzer, SpeechBrain).

Formula:

```
noise_power = signal_power / 10^(SNR_dB / 10)
noise = Normal(0, sqrt(noise_power))
```

Why not lower SNR (more noise): values like 20 dB become audible as a noticeable hiss on clean recordings.

### `_apply_bandpass_filter` — obfuscator.py
4th-order Butterworth bandpass filter, 80 Hz to 7600 Hz.

Why a bandpass: the core speech intelligibility band is 300 Hz – 3400 Hz (telephone quality). Extending to 80 Hz – 7600 Hz retains naturalness for wideband recordings. Crucially, ultra-low frequencies (below 80 Hz) and very high frequencies (above 7600 Hz) can carry speaker-specific spectral fingerprints that some embedding models pick up, even though they contribute little to speech intelligibility. Removing them strips an extra layer of identity.

Implementation: `scipy.signal.butter(4, [low, high], btype='band')` computes the filter coefficients; `lfilter(b, a, y)` applies them efficiently in one pass. `high` is clamped to 0.99 × Nyquist because the filter requires the cutoff to be strictly less than the Nyquist frequency.

### `process_audio` — obfuscator.py
The public method that the route handler calls. Takes a file path, runs all four stages in sequence, and returns the path to a new temporary WAV file.

Key decisions:
- `librosa.load(path, sr=None, mono=True)` — `sr=None` preserves the original sample rate (no unnecessary resampling). `mono=True` collapses stereo call recordings to a single channel, which is what all downstream stages expect.
- `tempfile.mkstemp(suffix=".wav")` — OS-level temp file with a unique name. The file descriptor is closed immediately after creation so `soundfile` can open it by name on Windows.
- `soundfile.write(..., subtype="PCM_16")` — writes a minimal PCM-16 WAV with no embedded metadata (no artist, recorder, original filename). This is intentional: the output file carries zero provenance.
- The caller (`routes.py`) is responsible for deleting the output file after sending the response.

---

## app/api/routes.py

### `_cleanup_files` — routes.py
Deletes one or more file paths from disk. It is passed to FastAPI's `BackgroundTasks`, which means it runs *after* the HTTP response body has been fully streamed to the client. This is critical: if you deleted the output file before returning `FileResponse`, the file would be gone before the client finished downloading it and the download would fail mid-stream.

### Validation order in `obfuscate_audio` — routes.py
The endpoint validates in this exact order for a reason:
1. Extension check first — cheapest, no I/O needed, fails fast.
2. Size check after reading bytes — we must read to know the size; reading is unavoidable.
3. Empty check — a zero-byte file would crash `librosa.load` with an unhelpful error.
4. Temp file write — only happens after all validation passes.
5. `process_audio` call — only after the file is safely on disk.

This means the expensive operations (disk write, audio processing) are never reached unless all cheap checks pass.

### `BackgroundTasks` pattern — routes.py
`background_tasks.add_task(_cleanup_files, input_path, output_path)` is registered *before* the `return FileResponse(...)`. FastAPI will call `_cleanup_files` only after the response generator is exhausted (i.e., the client has received the last byte). This gives us "clean up after yourself" semantics without blocking the response.

---

## app/main.py

### `lifespan` context manager — main.py
Replaces the deprecated `@app.on_event("startup")` / `@app.on_event("shutdown")` pattern that FastAPI removed in newer versions. The `asynccontextmanager` pattern is the now-standard way to run code at startup (before `yield`) and shutdown (after `yield`). Anything assigned before `yield` lives for the entire application lifetime.

### Global exception handlers — main.py
Two handlers are registered:
- `HTTPException` handler: logs the status code, method, path, and detail before delegating to FastAPI's default handler. Without this, 4xx errors are silently swallowed in logs.
- Bare `Exception` handler: catches anything that was not already caught — programming errors, unexpected library exceptions. Returns a generic JSON `{"detail": "..."}` instead of leaking a raw Python traceback to the client, which would be a security issue in production.

---

## app/core/config.py

### Why `pydantic_settings` instead of `pydantic.BaseSettings` — config.py
Pydantic v2 split `BaseSettings` into its own package (`pydantic-settings`). Importing from `pydantic` directly raises `ImportError` on Pydantic v2+. `SettingsConfigDict` replaces the nested `class Config` pattern from Pydantic v1.

---

## New Files Created

### tests/test_obfuscation.py
Created from scratch because the `tests/` directory was empty. The test suite exists for two reasons: (a) to verify the obfuscation pipeline actually modifies audio and doesn't silently pass through the original, and (b) to catch regressions if any of the four pipeline stages are changed. It uses `TestClient` from `httpx` (FastAPI's test transport) so the full FastAPI middleware stack (validation, exception handlers) is exercised without starting a real server.

The helper functions `_make_wav_bytes` and `_make_wav_file` generate a 440 Hz sine wave WAV programmatically using Python's `wave` module. This avoids shipping a binary audio fixture file in the repository and makes the tests fully self-contained.

### pytest.ini
Created to suppress third-party deprecation warnings from `audioread` and `librosa` internals that fire during the invalid-path test. These warnings come from library code we do not control (the `aifc` and `sunau` modules removed in Python 3.13, backfilled by the `standard-aifc` and `standard-sunau` packages that `audioread` installs as polyfills). They do not affect test results. The `pytest.ini` lives at the project root so pytest discovers it automatically when run from that directory.

### README.md
Created because the project had none. It documents the obfuscation pipeline stages, the API endpoints, how to run locally, how to build and run with Docker, environment variable configuration, and the project folder structure. This is the first file a new developer or reviewer reads.

### SUBMISSION_GUIDE.md
Created specifically for the internship submission deadline (February 20, 2026). It is a checklist-driven guide covering: final test verification, how to draw the data flow diagram for the video, a minute-by-minute video script for all three required sections, git commands to push the code, and the Google Form submission checklist.

### PROJECT_OVERVIEW.md
Created as a comprehensive technical write-up explaining what the skeleton looked like before, what was built, why each decision was made, a scalability analysis (current limits and what changes at 10,000 users), and 15 interview Q&As covering API design, audio processing, security, and production readiness. Intended as reference material for the video recording and any follow-up interview.

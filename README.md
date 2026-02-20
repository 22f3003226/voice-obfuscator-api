# Voice Obfuscation API

A production-ready REST API that sanitises customer call recordings by applying multi-stage voice obfuscation — preventing voiceprint extraction, speaker-embedding reuse, and deepfake/TTS cloning while keeping speech fully intelligible.

## Obfuscation Pipeline

| Stage | Method | What it disrupts |
|---|---|---|
| 1 | Pitch Shift (±2–4 semitones, randomised) | Fundamental frequency / F0 |
| 2 | Time Stretch (0.9×–1.1×, randomised) | Temporal cadence patterns |
| 3 | Gaussian Noise (SNR ≈ 30 dB) | Speaker embedding cosine similarity |
| 4 | Bandpass Filter (80–7600 Hz, Butterworth) | Spectral fingerprints |

## Project Structure

```
voice-obfuscation-api/
├── app/
│   ├── main.py          # FastAPI app, lifespan, exception handlers
│   ├── schemas.py       # Pydantic request/response models
│   ├── api/
│   │   └── routes.py    # POST /obfuscate, GET /health
│   ├── core/
│   │   └── config.py    # Settings via pydantic-settings
│   └── services/
│       └── obfuscator.py  # 4-stage obfuscation pipeline
├── tests/
│   └── test_obfuscation.py  # 18 pytest tests
├── Dockerfile
├── requirements.txt
└── pytest.ini
```

## Requirements

- Python 3.9+
- System packages: `libsndfile1`, `ffmpeg`

## Local Setup

```bash
# Install system dependencies (Ubuntu/Debian)
sudo apt-get install -y libsndfile1 ffmpeg

# Install Python dependencies
pip install -r requirements.txt

# Run the server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Running with Docker

```bash
docker build -t voice-obfuscation-api .
docker run -p 8000:8000 voice-obfuscation-api
```

## API Reference

### `GET /health`
Returns service status.

```json
{ "status": "ok", "service": "Voice Obfuscation API" }
```

### `POST /obfuscate`
Upload an audio file and receive the obfuscated version.

- **Content-Type:** `multipart/form-data`
- **Field:** `file` — `.wav` or `.mp3`, max 25 MB
- **Response:** `audio/wav` file download

```bash
curl -X POST http://localhost:8000/obfuscate \
  -F "file=@call_recording.wav" \
  --output obfuscated.wav
```

## Running Tests

```bash
pytest tests/ -v
```

## Configuration

| Variable | Default | Description |
|---|---|---|
| `APP_NAME` | `Voice Obfuscation API` | Service name shown in logs |
| `MAX_FILE_SIZE_MB` | `25` | Upload size limit |
| `DEBUG` | `false` | Enable debug logging |

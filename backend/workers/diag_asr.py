"""Дијагноза на препознавањето: дали снимката има глас и дали GPU-то (fp16) дава ист текст како CPU (fp32).

    ~/.local/share/klikni-nauchi/venv/bin/python backend/workers/diag_asr.py /tmp/glas.wav
"""
import subprocess
import sys
import time

import numpy as np
import torch

BASE = "openai/whisper-large-v3-turbo"
LORA = "vezilka-ai/vezilka-whisper-large-v3-turbo-mk-lora"
SR = 16000


def hub(repo):
    from huggingface_hub import snapshot_download
    try:
        return snapshot_download(repo, local_files_only=True)
    except Exception:
        return snapshot_download(repo)


def run(model, proc, audio, dev, dtype, label):
    f = proc(audio, sampling_rate=SR, return_tensors="pt", return_attention_mask=True)
    x = f.input_features.to(dev, dtype)
    t0 = time.time()
    with torch.inference_mode():
        enc = model.get_encoder()(x).last_hidden_state
        bad = bool(torch.isnan(enc).any() or torch.isinf(enc).any())
        ids = model.generate(x, attention_mask=f.attention_mask.to(dev), language="mk", task="transcribe")
    raw = proc.batch_decode(ids, skip_special_tokens=False)[0]
    text = proc.batch_decode(ids, skip_special_tokens=True)[0].strip()
    print(f"\n[{label}] {time.time() - t0:.1f} с | NaN/Inf во енкодерот: {'ДА ⚠' if bad else 'не'}")
    print("   токени:", raw[:160])
    print("   текст: „" + text + "“")


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/glas.wav"
    pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    audio = np.frombuffer(pcm, np.float32)
    rms, peak = float(np.sqrt(np.mean(audio ** 2))), float(np.abs(audio).max())
    db = lambda v: 20 * np.log10(max(v, 1e-9))  # noqa: E731
    print(f"СНИМКА: {len(audio) / SR:.1f} с | RMS {db(rms):.0f} dBFS | врв {db(peak):.0f} dBFS"
          + ("   ⚠ речиси тишина — микрофонот не снима (провери во Settings → Sound → Input)" if db(rms) < -50 else ""))
    if torch.cuda.is_available():
        p = torch.cuda.get_device_properties(0)
        free, total = torch.cuda.mem_get_info()
        print(f"GPU: {p.name} | compute {p.major}.{p.minor} | слободно {free / 2**30:.1f} од {total / 2**30:.1f} GB | torch {torch.__version__}")
    else:
        print("GPU: нема (torch.cuda.is_available() = False)")

    from peft import PeftModel
    from transformers import WhisperForConditionalGeneration, WhisperProcessor
    t0 = time.time()
    base = hub(BASE)
    proc = WhisperProcessor.from_pretrained(base)
    model = WhisperForConditionalGeneration.from_pretrained(base).float()   # transformers 5 вчитува fp16 од фајлот
    print("јазикот mk во моделот:", "<|mk|>" in (getattr(model.generation_config, "lang_to_id", None) or {}))
    model = PeftModel.from_pretrained(model, hub(LORA)).merge_and_unload().eval()
    print(f"моделот е вчитан за {time.time() - t0:.0f} с")

    run(model, proc, audio, "cpu", torch.float32, "CPU fp32")
    if torch.cuda.is_available():
        model = model.to("cuda", dtype=torch.float16)
        run(model, proc, audio, "cuda", torch.float16, "GPU fp16")
        try:
            model = model.to(dtype=torch.float32)
            torch.cuda.empty_cache()
            run(model, proc, audio, "cuda", torch.float32, "GPU fp32")
        except torch.cuda.OutOfMemoryError:
            print("\n[GPU fp32] нема доволно меморија на GPU-то")


if __name__ == "__main__":
    main()

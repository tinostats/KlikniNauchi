"""Каде оди времето при препознавање: декодирање, спектрограм, енкодер, декодер (GPU fp16, како во апликацијата).

    ~/.local/share/klikni-nauchi/venv/bin/python backend/workers/diag_speed.py /tmp/glas2.wav
"""
import subprocess
import sys
import time

import numpy as np
import torch
from huggingface_hub import snapshot_download
from peft import PeftModel
from transformers import WhisperForConditionalGeneration, WhisperProcessor

SR = 16000


def tick(label, t0, sync=True):
    if sync and torch.cuda.is_available():
        torch.cuda.synchronize()
    print(f"   {label:<28} {time.time() - t0:6.2f} с")
    return time.time()


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/glas2.wav"
    print("torch нишки:", torch.get_num_threads(), "| GPU:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "нема")
    base = snapshot_download("openai/whisper-large-v3-turbo", local_files_only=True)
    proc = WhisperProcessor.from_pretrained(base)
    model = WhisperForConditionalGeneration.from_pretrained(base).float()
    model = PeftModel.from_pretrained(model, snapshot_download("vezilka-ai/vezilka-whisper-large-v3-turbo-mk-lora", local_files_only=True)).merge_and_unload()
    model = model.to("cuda:0", dtype=torch.float16).eval()
    for run in (1, 2, 3):
        print(f"\nкруг {run}:")
        t = time.time()
        pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                             capture_output=True, check=True).stdout
        audio = np.frombuffer(pcm, np.float32)
        t = tick("ffmpeg декодирање", t, False)
        f = proc(audio, sampling_rate=SR, return_tensors="pt", return_attention_mask=True)
        t = tick("спектрограм (CPU)", t, False)
        x = f.input_features.to("cuda:0", torch.float16)
        with torch.inference_mode():
            model.get_encoder()(x)
            t = tick("енкодер (GPU)", t)
            ids = model.generate(x, attention_mask=f.attention_mask.to("cuda:0"), language="mk", task="transcribe")
            t = tick(f"generate ({ids.shape[1]} токени)", t)
        print("   текст:", proc.batch_decode(ids, skip_special_tokens=True)[0].strip())


if __name__ == "__main__":
    main()

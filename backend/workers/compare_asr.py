"""Споредба на моделите за говор врз иста снимка: faster-whisper (како за предавањата), VEZILKA LoRA, чист turbo,
и VEZILKA LoRA со „подсетник“ (прашањето како prompt, за да ги погоди термините).

    ~/anaconda3/bin/python backend/workers/compare_asr.py /tmp/glas3.wav ["подсетник со термини"]
(anaconda има и faster-whisper и transformers+peft.)
"""
import gc
import subprocess
import sys
import time

import numpy as np

SR = 16000
PROMPT = "Баесова формула, веројатност на А при услов Б, тотална веројатност, настан, распределба."


def load(path):
    pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(pcm, np.float32).copy()


def free():
    gc.collect()
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass


def faster(audio):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("[faster-whisper] не е инсталиран во овој python")
        return
    for name in ("large-v3", "large-v3-turbo", "turbo", "large-v2", "medium"):
        for device, ct in (("cuda", "float16"), ("cuda", "int8_float16"), ("cpu", "int8")):
            try:
                m = WhisperModel(name, device=device, compute_type=ct, local_files_only=True)
            except Exception:
                continue
            for beam in (1, 5):
                t0 = time.time()
                segs, _ = m.transcribe(audio, language="mk", beam_size=beam, vad_filter=True)
                text = " ".join(s.text.strip() for s in segs)
                print(f"[faster-whisper {name} · {device} {ct} · beam {beam}] {time.time() - t0:.1f} с\n    „{text}“")
            del m
            free()
            return
    print("[faster-whisper] нема симнат модел во кешот (large-v3 / turbo / medium)")


def hf(audio, lora, prompt=None):
    import torch
    from huggingface_hub import snapshot_download
    from transformers import WhisperForConditionalGeneration, WhisperProcessor
    base = snapshot_download("openai/whisper-large-v3-turbo", local_files_only=True)
    proc = WhisperProcessor.from_pretrained(base)
    model = WhisperForConditionalGeneration.from_pretrained(base).float()
    if lora:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, snapshot_download("vezilka-ai/vezilka-whisper-large-v3-turbo-mk-lora",
                                                                   local_files_only=True)).merge_and_unload()
    dev = "cuda:0" if torch.cuda.is_available() else "cpu"
    dt = torch.float16 if dev != "cpu" else torch.float32
    model = model.to(dev, dtype=dt).eval()
    f = proc(audio, sampling_rate=SR, return_tensors="pt", return_attention_mask=True)
    name = ("VEZILKA LoRA" if lora else "чист turbo") + (" + prompt" if prompt else "")
    for beam in (1, 5):
        kw = {"language": "mk", "task": "transcribe", "num_beams": beam}
        if prompt:
            kw["prompt_ids"] = proc.get_prompt_ids(prompt, return_tensors="pt").to(dev)
        t0 = time.time()
        with torch.inference_mode():
            ids = model.generate(f.input_features.to(dev, dt), attention_mask=f.attention_mask.to(dev), **kw)
        text = proc.batch_decode(ids, skip_special_tokens=True)[0].strip()
        if prompt and text.startswith(prompt.strip()):
            text = text[len(prompt.strip()):].strip()
        print(f"[{name} · {dev} · beam {beam}] {time.time() - t0:.1f} с\n    „{text}“")
    del model
    free()


def main():
    global PROMPT
    if len(sys.argv) > 2:
        PROMPT = sys.argv[2]
    audio = load(sys.argv[1] if len(sys.argv) > 1 else "/tmp/glas3.wav")
    print(f"снимка: {len(audio) / SR:.1f} с\n")
    faster(audio)
    hf(audio, lora=False)
    hf(audio, lora=True)
    hf(audio, lora=True, prompt=PROMPT)


if __name__ == "__main__":
    main()

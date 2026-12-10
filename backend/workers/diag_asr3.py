"""Трета дијагноза: точно како во упатството на VEZILKA (pipeline, beam 4), врз снимка со познат текст.

    ~/.local/share/klikni-nauchi/venv/bin/python backend/workers/diag_asr3.py [/tmp/glas.wav]
Прави и тест-снимка со espeak-ng („познат текст“), па ги пробува и базата и VEZILKA LoRA на двете.
"""
import subprocess
import sys
import time

import torch
from huggingface_hub import snapshot_download
from peft import PeftModel
from transformers import WhisperForConditionalGeneration, WhisperProcessor, pipeline

KNOWN = "Условната веројатност е еднаква на веројатноста на пресекот поделена со веројатноста на условот."


def main():
    files = []
    es = "/tmp/kn-espeak.wav"
    try:
        subprocess.run(["espeak-ng", "-v", "mk", "-s", "140", "-w", es, KNOWN], check=True)
        files.append((es, KNOWN))
    except Exception as e:
        print("espeak-ng не тргна:", e)
    for p in sys.argv[1:] or ["/tmp/glas.wav"]:
        files.append((p, None))

    base_id, lora_id = "openai/whisper-large-v3-turbo", "vezilka-ai/vezilka-whisper-large-v3-turbo-mk-lora"
    proc = WhisperProcessor.from_pretrained(snapshot_download(base_id, local_files_only=True))
    for label, lora in (("БАЗА", False), ("VEZILKA LoRA", True)):
        model = WhisperForConditionalGeneration.from_pretrained(snapshot_download(base_id, local_files_only=True), dtype=torch.float32)
        if lora:
            model = PeftModel.from_pretrained(model, snapshot_download(lora_id, local_files_only=True)).merge_and_unload()
        asr = pipeline("automatic-speech-recognition", model=model, tokenizer=proc.tokenizer, feature_extractor=proc.feature_extractor,
                       device="cpu")   # fp32 на GPU не собира во 4 GB
        for path, truth in files:
            for beams in (1, 4):
                t0 = time.time()
                out = asr(path, generate_kwargs={"language": "macedonian", "task": "transcribe", "num_beams": beams})["text"].strip()
                print(f"[{label} · beam {beams} · {path.split('/')[-1]}] {time.time() - t0:.0f} с: „{out}“")
        del asr, model
    print("\nТочниот текст на тест-снимката:", KNOWN)


if __name__ == "__main__":
    main()

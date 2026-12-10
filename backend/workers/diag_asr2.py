"""Втора дијагноза: дали е виновен моделот, LoRA-та или generate() во transformers 5.

    ~/.local/share/klikni-nauchi/venv/bin/python backend/workers/diag_asr2.py /tmp/glas.wav
Сè на CPU fp32 (бавно, но сигурно), без GPU.
"""
import json
import os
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
    return snapshot_download(repo, local_files_only=True)


def manual(model, proc, x, lang="<|mk|>", n=60):
    """Обично greedy декодирање без generate(): ако ова е добро, а generate не — бубачка во generate."""
    tok = proc.tokenizer
    ids = [tok.convert_tokens_to_ids(t) for t in ("<|startoftranscript|>", lang, "<|transcribe|>", "<|notimestamps|>")]
    eos = tok.convert_tokens_to_ids("<|endoftext|>")
    with torch.inference_mode():
        enc = model.model.encoder(x).last_hidden_state
        for _ in range(n):
            out = model.model.decoder(input_ids=torch.tensor([ids]), encoder_hidden_states=enc).last_hidden_state
            nxt = int(model.proj_out(out[:, -1]).argmax(-1))
            if nxt == eos:
                break
            ids.append(nxt)
    return tok.decode(ids[4:], skip_special_tokens=True).strip()


def test(model, proc, x, mask, label):
    t0 = time.time()
    with torch.inference_mode():
        g = model.generate(x, language="mk", task="transcribe")
    a = proc.batch_decode(g, skip_special_tokens=True)[0].strip()
    print(f"\n[{label}] generate (без маска): „{a}“   ids={g[0][:12].tolist()}")
    with torch.inference_mode():
        g = model.generate(x, attention_mask=mask, language="mk", task="transcribe")
    print(f"[{label}] generate (со маска):  „{proc.batch_decode(g, skip_special_tokens=True)[0].strip()}“")
    print(f"[{label}] рачно greedy:          „{manual(model, proc, x)}“   ({time.time() - t0:.0f} с)")


def main():
    import peft
    import transformers
    print("transformers", transformers.__version__, "| peft", peft.__version__, "| torch", torch.__version__)
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/glas.wav"
    pcm = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    audio = np.frombuffer(pcm, np.float32).copy()
    from transformers import WhisperForConditionalGeneration, WhisperProcessor
    base = hub(BASE)
    proc = WhisperProcessor.from_pretrained(base)
    f = proc(audio, sampling_rate=SR, return_tensors="pt", return_attention_mask=True)
    x = f.input_features.float()
    print("влез:", tuple(x.shape), "мин/макс", round(float(x.min()), 2), round(float(x.max()), 2))

    model = WhisperForConditionalGeneration.from_pretrained(base).float().eval()
    pe, emb = model.proj_out.weight, model.model.decoder.embed_tokens.weight
    print("proj_out врзан со embed_tokens:", pe.data_ptr() == emb.data_ptr(), "| исти вредности:", bool(torch.equal(pe, emb)))
    if not torch.equal(pe, emb):
        print("⚠ proj_out НЕ е врзан — го врзувам рачно и пробувам пак")
    test(model, proc, x, f.attention_mask, "БАЗА")
    if not torch.equal(pe, emb):
        model.proj_out.weight = model.model.decoder.embed_tokens.weight
        test(model, proc, x, f.attention_mask, "БАЗА + рачно врзан proj_out")

    lp = hub(LORA)
    cfg = json.load(open(os.path.join(lp, "adapter_config.json")))
    print("\nLoRA:", {k: cfg.get(k) for k in ("base_model_name_or_path", "r", "lora_alpha", "target_modules", "modules_to_save", "peft_type")})
    print("фајлови:", sorted(os.listdir(lp)))
    from peft import PeftModel
    pm = PeftModel.from_pretrained(model, lp)
    n = sum(1 for name, _ in pm.named_modules() if name.endswith("lora_A"))
    print("вметнати LoRA модули:", n)
    merged = pm.merge_and_unload().eval()
    print("proj_out врзан по спојување:", bool(torch.equal(merged.proj_out.weight, merged.model.decoder.embed_tokens.weight)))
    test(merged, proc, x, f.attention_mask, "VEZILKA LoRA")


if __name__ == "__main__":
    main()

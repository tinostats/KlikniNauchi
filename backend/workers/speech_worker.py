#!/usr/bin/env python3
"""Говор за Кликни Научи, во посебен процес (за да не го товари серверот со torch).

    python -I speech_worker.py asr   # говор → текст: VEZILKA Whisper (LoRA врз whisper-large-v3-turbo)
    python -I speech_worker.py tts   # текст → говор: VITS модел од Hugging Face (TTS_MODEL во .env)

Протокол: на stdin по еден JSON ред {"id": 1, "op": "asr", "path": "снимка.webm"} или
{"id": 2, "op": "tts", "text": "...", "out": "излез.wav"}; на stdout одговор `@@KN {"id": 1, "text": "..."}`.
Сè друго што печатат библиотеките оди во stderr (data/speech-*.log).

Се пушта со python што има torch + transformers (+ peft за VEZILKA LoRA) или faster-whisper.
Моделите ги зема од кешот на Hugging Face; ако ги нема, ги симнува еднаш.
"""
import json
import os
import subprocess
import sys
import time
import traceback

OUT = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
os.dup2(2, 1)  # print-овите од библиотеките да не го расипат протоколот

ROLE = sys.argv[1] if len(sys.argv) > 1 else "asr"
BASE = os.environ.get("KN_ASR_BASE") or "openai/whisper-large-v3-turbo"
LORA = os.environ.get("KN_ASR_LORA") or "vezilka-ai/vezilka-whisper-large-v3-turbo-mk-lora"
MODE = (os.environ.get("KN_ASR_MODEL") or "").lower()       # "", vezilka, whisper, faster-whisper
DEVICE = (os.environ.get("KN_ASR_DEVICE") or "auto").lower()  # auto, gpu16, gpu32, cpu
SILENCE_DB = -50.0
TTS = os.environ.get("KN_TTS_MODEL") or ""
SR = 16000


def send(**kw):
    OUT.write("@@KN " + json.dumps(kw, ensure_ascii=False) + "\n")
    OUT.flush()


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


def hub(repo):
    """Локална патека до моделот: прво од кешот (без интернет), инаку го симнува."""
    from huggingface_hub import snapshot_download
    try:
        return snapshot_download(repo, local_files_only=True)
    except Exception:
        log("го симнувам", repo)
        return snapshot_download(repo)


def device():
    import torch
    if torch.cuda.is_available():
        try:
            torch.zeros(1).cuda()
            return "cuda:0", torch.float16
        except Exception as e:  # драјверот не ја поддржува оваа верзија на CUDA и сл.
            log("CUDA не работи, одам на CPU:", e)
    return "cpu", torch.float32


def asr_device():
    """Каде и со која прецизност да работи Whisper. По дифолт GPU fp16; ако енкодерот даде NaN
    (се случува на некои GTX 16xx), `_check_fp16` сам префрла на fp32 (или CPU ако нема меморија)."""
    import torch
    if DEVICE == "cpu" or not torch.cuda.is_available():
        return "cpu", torch.float32
    if DEVICE == "gpu32":
        return "cuda:0", torch.float32
    return "cuda:0", torch.float16


def loudness(audio):
    import numpy as np
    return 20 * float(np.log10(max(float(np.sqrt(np.mean(audio ** 2))) if len(audio) else 0.0, 1e-9)))


def decode(path):
    """Секој формат (webm/opus од прелистувачот, wav, mp3…) → 16 kHz моно float32, преку ffmpeg."""
    import numpy as np
    out = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32)


class HfWhisper:
    def __init__(self, lora):
        from transformers import WhisperForConditionalGeneration, WhisperProcessor
        import torch
        self.dev, self.dtype = asr_device()
        base = hub(BASE)
        model = WhisperForConditionalGeneration.from_pretrained(base).float()  # transformers 5 го вчитува во fp16; LoRA ја спојуваме во fp32
        self.engine = "whisper-large-v3-turbo"
        if lora:
            from peft import PeftModel
            model = PeftModel.from_pretrained(model, hub(LORA)).merge_and_unload()
            self.engine = "VEZILKA Whisper"
        self.lora = lora
        try:
            self.model = model.to(self.dev, dtype=self.dtype).eval()
        except torch.cuda.OutOfMemoryError:
            log("нема доволно меморија на GPU-то, одам на CPU")
            torch.cuda.empty_cache()
            self.dev, self.dtype = "cpu", torch.float32
            self.model = model.to("cpu", dtype=torch.float32).eval()
        self.proc = WhisperProcessor.from_pretrained(base)
        self.checked = self.dtype != torch.float16
        self._name()

    def _name(self):
        import torch
        self.engine = ("VEZILKA Whisper" if self.lora else "whisper-large-v3-turbo") + " · " + (
            "CPU" if self.dev == "cpu" else "GPU" + (" fp16" if self.dtype == torch.float16 else " fp32"))

    def _check_fp16(self, audio):
        """Првиот пат со fp16: ако енкодерот дава NaN (GTX 16xx и сл.), премини трајно на fp32."""
        import torch
        self.checked = True
        f = self.proc(audio[:30 * SR], sampling_rate=SR, return_tensors="pt")
        with torch.inference_mode():
            enc = self.model.get_encoder()(f.input_features.to(self.dev, self.dtype)).last_hidden_state
        if bool(torch.isnan(enc).any() or torch.isinf(enc).any()):
            log("fp16 дава NaN на оваа картичка → fp32")
            try:
                self.model = self.model.to(dtype=torch.float32)
                self.dtype = torch.float32
            except torch.cuda.OutOfMemoryError:
                self.model = self.model.to("cpu", dtype=torch.float32)
                self.dev, self.dtype = "cpu", torch.float32
            torch.cuda.empty_cache()
            self._name()

    def _gen(self, audio, long, prompt=None):
        import torch
        if long:
            f = self.proc(audio, sampling_rate=SR, return_tensors="pt", truncation=False, padding="longest", return_attention_mask=True)
        else:
            f = self.proc(audio, sampling_rate=SR, return_tensors="pt", return_attention_mask=True)
        kw = {"language": "mk", "task": "transcribe"}
        if long:
            kw.update(return_timestamps=True, condition_on_prev_tokens=False)
        if prompt:   # „подсетник“: текстот на прашањето, за да ги погоди термините (Баесова формула, при услов…)
            kw["prompt_ids"] = self.proc.get_prompt_ids(prompt, return_tensors="pt").to(self.dev)
        with torch.inference_mode():
            ids = self.model.generate(f.input_features.to(self.dev, self.dtype), attention_mask=f.attention_mask.to(self.dev), **kw)
        text = self.proc.batch_decode(ids, skip_special_tokens=True)[0].strip()
        if prompt and text.startswith(prompt.strip()):
            text = text[len(prompt.strip()):].strip()
        return text

    def segments(self, audio, prompt=None):
        """Еден прозорец (≤ 30 с) → [(почеток, крај, текст)] со времиња од Whisper (секунди од почетокот на прозорецот)."""
        import torch
        if not self.checked:
            self._check_fp16(audio)
        f = self.proc(audio, sampling_rate=SR, return_tensors="pt", return_attention_mask=True)
        kw = {"language": "mk", "task": "transcribe", "return_timestamps": True}
        if prompt:
            kw["prompt_ids"] = self.proc.get_prompt_ids(prompt, return_tensors="pt").to(self.dev)
        with torch.inference_mode():
            ids = self.model.generate(f.input_features.to(self.dev, self.dtype), attention_mask=f.attention_mask.to(self.dev), **kw)
        seq = ids[0].tolist() if hasattr(ids, "tolist") else list(ids[0])
        tok = self.proc.tokenizer
        out = []
        try:
            dec = tok.decode(seq, output_offsets=True, skip_special_tokens=False)
            for o in (dec.get("offsets") or []) if isinstance(dec, dict) else []:
                t = (o.get("text") or "").strip()
                a, b = (o.get("timestamp") or (0.0, None))[:2]
                if t:
                    out.append((float(a or 0.0), float(b) if b is not None else None, t))
        except Exception:
            log("output_offsets не работи, цел прозорец како еден ред:\n" + traceback.format_exc())
        if not out:
            t = self.proc.batch_decode(ids, skip_special_tokens=True)[0].strip()
            if t:
                out = [(0.0, len(audio) / SR, t)]
        if prompt:
            p0 = prompt.strip()
            out = [(a, b, t[len(p0):].strip() if t.startswith(p0) else t) for a, b, t in out]
        return [x for x in out if x[2]]

    def __call__(self, audio, prompt=None):
        if loudness(audio) < SILENCE_DB:
            return ""                          # тишина: Whisper би измислил текст
        if not self.checked:
            self._check_fp16(audio)
        if len(audio) <= 30 * SR:
            return self._gen(audio, False, prompt)
        try:
            return self._gen(audio, True, prompt)       # долга снимка: Whisper сам ја сече по 30 с
        except Exception:
            log("долгата транскрипција не успеа, сечам рачно:\n" + traceback.format_exc())
            step = 28 * SR
            return " ".join(t for t in (self._gen(audio[i:i + step], False, prompt) for i in range(0, len(audio), step)) if t)


class FasterWhisper:
    def __init__(self):
        from faster_whisper import WhisperModel
        try:
            import ctranslate2
            cuda = ctranslate2.get_cuda_device_count() > 0
        except Exception:
            cuda = False
        name = os.environ.get("KN_FW_MODEL") or "large-v3-turbo"
        self.model = WhisperModel(name, device="cuda" if cuda else "cpu", compute_type="float16" if cuda else "int8")
        self.engine = f"faster-whisper {name} · {'GPU' if cuda else 'CPU'}"

    def segments(self, audio, prompt=None):
        segs, _ = self.model.transcribe(audio, language="mk", vad_filter=True, beam_size=1, initial_prompt=prompt or None)
        return [(s.start, s.end, s.text.strip()) for s in segs if s.text.strip()]

    def __call__(self, audio, prompt=None):
        if loudness(audio) < SILENCE_DB:
            return ""
        segs, _ = self.model.transcribe(audio, language="mk", vad_filter=True, beam_size=5, initial_prompt=prompt or None)
        return " ".join(s.text.strip() for s in segs).strip()


def cut_points(audio, win=30.0, look=6.0):
    """Каде да се сече долга снимка: на најтивкиот дел во последните `look` секунди од секој прозорец."""
    import numpy as np
    n, step, frame = len(audio), int(win * SR), int(0.1 * SR)
    cuts, start = [0], 0
    while n - start > step:
        lo, hi = start + int((win - look) * SR), start + step
        seg = audio[lo:hi]
        k = len(seg) // frame
        if k:
            e = (seg[:k * frame].reshape(k, frame) ** 2).mean(axis=1)
            cut = lo + int(np.argmin(e)) * frame
        else:
            cut = hi
        cuts.append(cut)
        start = cut
    cuts.append(n)
    return cuts


_LONG = {}   # снимката што се транскрибира: декодирана еднаш, па прозорец по прозорец


def transcribe_window(model, req):
    """Еден прозорец од долга снимка → сегменти со време од почетокот на снимката.
    Серверот бара прозорец по прозорец, па меѓу нив може да помине и препознавање на усен одговор."""
    path = req["path"]
    if _LONG.get("path") != path:
        _LONG.clear()
        audio = decode(path)
        _LONG.update(path=path, audio=audio, cuts=cut_points(audio) if hasattr(model, "proc") else [0, len(audio)])
    audio, cuts = _LONG["audio"], _LONG["cuts"]
    i, n = int(req.get("i") or 0), len(cuts) - 1
    out = []
    if i < n:
        a, b = cuts[i], cuts[i + 1]
        chunk = audio[a:b]
        if len(chunk) > SR // 2 and loudness(chunk) >= SILENCE_DB:
            out = [[round(a / SR + s0, 2), text] for s0, _s1, text in model.segments(chunk, req.get("prompt") or None)]
    return {"segments": out, "i": i, "n": n, "end": round(cuts[min(i + 1, n)] / SR, 1), "total": round(len(audio) / SR, 1)}


def make_asr():
    order = {"faster-whisper": ["fw"], "whisper": ["hf"], "vezilka": ["lora"]}.get(MODE, ["lora", "hf", "fw"])
    errors = []
    for k in order:
        try:
            m = {"lora": lambda: HfWhisper(True), "hf": lambda: HfWhisper(False), "fw": FasterWhisper}[k]()
            log("ASR подготвен:", m.engine)
            return m
        except Exception as e:
            log(f"{k} не тргна:\n" + traceback.format_exc())
            errors.append(f"{k}: {type(e).__name__}: {e}")
            try:
                import torch
                torch.cuda.empty_cache()
            except Exception:
                pass
    raise RuntimeError(" | ".join(errors)[:600])


class MmsTts:
    def __init__(self):
        from transformers import AutoTokenizer, VitsModel
        if not TTS:
            raise RuntimeError("не е поставен TTS_MODEL")
        path = hub(TTS)
        self.tok = AutoTokenizer.from_pretrained(path)
        if getattr(self.tok, "is_uroman", False):
            raise RuntimeError("моделот бара uroman (латиница)")
        self.dev = device()[0]
        self.model = VitsModel.from_pretrained(path).to(self.dev).eval()
        self.rate = self.model.config.sampling_rate
        self.engine = TTS.split("/")[-1]

    def __call__(self, text, out):
        import re
        import wave

        import numpy as np
        import torch
        torch.manual_seed(0)  # VITS е случаен; исто прашање → ист глас
        pieces, cur = [], ""
        for s in re.split(r"(?<=[.!?;:])\s+|\n+", text):
            if len(cur) + len(s) > 280 and cur:
                pieces.append(cur)
                cur = ""
            cur = (cur + " " + s).strip()
        if cur:
            pieces.append(cur)
        audio, pause = [], np.zeros(int(self.rate * 0.3), np.float32)
        for p in pieces:
            inp = self.tok(p, return_tensors="pt").to(self.dev)
            if inp["input_ids"].shape[1] < 2:
                continue
            with torch.inference_mode():
                audio += [self.model(**inp).waveform[0].float().cpu().numpy(), pause]
        if not audio:
            raise RuntimeError("нема што да се прочита")
        pcm = (np.clip(np.concatenate(audio), -1, 1) * 32767).astype("<i2")
        with wave.open(out, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(self.rate)
            f.writeframes(pcm.tobytes())


def main():
    model, failed = None, None
    send(ready=True, role=ROLE, pid=os.getpid(), python=sys.executable)
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        rid, op = req.get("id"), req.get("op")
        try:
            if model is None:
                if failed and time.time() - failed[0] < 60:
                    raise RuntimeError(failed[1])
                t0 = time.time()
                try:
                    model = make_asr() if ROLE == "asr" else MmsTts()
                except Exception as e:
                    failed = (time.time(), f"{type(e).__name__}: {e}"[:600])
                    raise
                log(f"моделот е вчитан за {time.time() - t0:.1f} с")
            t0 = time.time()
            if op == "warm":
                send(id=rid, engine=model.engine)
            elif op == "tw":
                send(id=rid, engine=model.engine, **transcribe_window(model, req))
            elif op == "tw_free":
                _LONG.clear()
                send(id=rid, ok=True)
            elif op == "asr":
                text = model(decode(req["path"]), (req.get("prompt") or "")[:240] or None)
                send(id=rid, text=text, engine=model.engine, sec=round(time.time() - t0, 2))
            elif op == "tts":
                model(req["text"], req["out"])
                send(id=rid, out=req["out"], engine=model.engine, sec=round(time.time() - t0, 2))
            else:
                send(id=rid, error=f"непозната операција {op}")
        except Exception as e:
            log(traceback.format_exc())
            send(id=rid, error=f"{type(e).__name__}: {e}"[:600])


if __name__ == "__main__":
    main()

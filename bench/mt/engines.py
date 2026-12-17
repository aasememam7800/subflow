# -*- coding: utf-8 -*-
"""Offline MT engine adapters for the SubFlow benchmark.

Every adapter runs on the stack the app already ships for Argos:
CTranslate2 (CPU, int8) + sentencepiece. Nothing here imports product code,
so the benchmark can be run on a clean checkout.

Adapters
    argos   : the .argosmodel packages translate.py uses today
    opus    : Helsinki-NLP OPUS-MT (Marian), converted to CTranslate2
    nllb    : NLLB-200-distilled-600M, converted to CTranslate2 int8
    m2m100  : M2M100-418M, converted to CTranslate2
    hymt3   : Hy-MT3-1.8B GGUF through a local llama-server (optional)

All adapters expose translate(texts) -> list[str] and keep their own
tokenizer details (language tokens, spm models) private.
"""
import json
import os
import urllib.request

import ctranslate2
import sentencepiece as spm

# Same pairing table as translate.py (package name -> version in the app).
ARGOS_PACKAGES = {
    "ar_en": "1_0",
    "en_ar": "1_0",
    "en_ko": "1_1",
    "ko_en": "1_1",
    "en_ja": "1_1",
    "ja_en": "1_1",
}

# NLLB / M2M100 language codes for the pairs this benchmark covers.
NLLB_CODE = {"ar": "arb_Arab", "en": "eng_Latn", "ja": "jpn_Jpan", "ko": "kor_Hang"}
M2M_CODE = {"ar": "ar", "en": "en", "ja": "ja", "ko": "ko"}


def argos_route(src, dst):
    """Package list needed for a direction, pivoting through English like the app."""
    direct = "%s_%s" % (src, dst)
    if direct in ARGOS_PACKAGES:
        return [direct]
    if src != "en" and dst != "en":
        first, second = "%s_en" % src, "en_%s" % dst
        if first in ARGOS_PACKAGES and second in ARGOS_PACKAGES:
            return [first, second]
    return []


def _argos_model_dir(base):
    """Argos packages nest their payload one level down (translate.py._flatten)."""
    if os.path.isdir(os.path.join(base, "model")):
        return base
    for name in sorted(os.listdir(base)):
        inner = os.path.join(base, name)
        if os.path.isdir(os.path.join(inner, "model")):
            return inner
    raise RuntimeError("no model/ directory under %s" % base)


class CT2Seq2Seq(object):
    """Shared CTranslate2 plumbing: batching, int8, beam search."""

    def __init__(self, beam_size=4, batch_size=16, inter_threads=1, intra_threads=0,
                 compute_type="int8", no_repeat_ngram_size=0, length_penalty=1.0):
        self.beam_size = beam_size
        self.batch_size = batch_size
        self.inter_threads = inter_threads
        self.intra_threads = intra_threads
        self.compute_type = compute_type
        self.no_repeat_ngram_size = no_repeat_ngram_size
        self.length_penalty = length_penalty

    def _translator(self, model_dir):
        return ctranslate2.Translator(
            model_dir,
            device="cpu",
            compute_type=self.compute_type,
            inter_threads=self.inter_threads,
            intra_threads=self.intra_threads,
        )

    def _run(self, translator, batches, target_prefix=None):
        out = []
        for index in range(0, len(batches), self.batch_size):
            chunk = batches[index:index + self.batch_size]
            kwargs = {"beam_size": self.beam_size, "max_batch_size": self.batch_size,
                      "length_penalty": self.length_penalty}
            if self.no_repeat_ngram_size:
                kwargs["no_repeat_ngram_size"] = self.no_repeat_ngram_size
            if target_prefix is not None:
                kwargs["target_prefix"] = [[target_prefix]] * len(chunk)
            results = translator.translate_batch(chunk, **kwargs)
            out.extend(result.hypotheses[0] for result in results)
        return out


class Argos(CT2Seq2Seq):
    """The engine the app ships as its offline default today."""

    name = "argos"

    def __init__(self, models_dir, src, dst, **kwargs):
        CT2Seq2Seq.__init__(self, **kwargs)
        self.models_dir = models_dir
        self.pairs = argos_route(src, dst)
        if not self.pairs:
            raise RuntimeError("argos has no route for %s->%s" % (src, dst))
        self._loaded = []

    def load(self):
        for pair in self.pairs:
            base = _argos_model_dir(os.path.join(self.models_dir_pair(pair)))
            translator = self._translator(os.path.join(base, "model"))
            tokenizer = spm.SentencePieceProcessor(
                model_file=os.path.join(base, "sentencepiece.model"))
            self._loaded.append((translator, tokenizer))
        return self

    def models_dir_pair(self, pair):
        return os.path.join(self.models_dir, "argos-" + pair)

    @property
    def model_dirs(self):
        return [os.path.join(self.models_dir, "argos-" + pair) for pair in self.pairs]

    def translate(self, texts):
        if not self._loaded:
            self.load()
        output = list(texts)
        for translator, tokenizer in self._loaded:
            batches = [tokenizer.encode(text, out_type=str) for text in output]
            pieces = self._run(translator, batches)
            output = [tokenizer.decode(piece) for piece in pieces]
        return output


class OpusMT(CT2Seq2Seq):
    """Helsinki-NLP OPUS-MT (Marian) converted to CTranslate2."""

    name = "opus"

    def __init__(self, models_dir, src, dst, model_name=None, **kwargs):
        CT2Seq2Seq.__init__(self, **kwargs)
        self.dir = os.path.join(models_dir, model_name or ("opus-%s-%s" % (src, dst)))
        if not os.path.isdir(self.dir):
            raise RuntimeError("opus model not found: %s" % self.dir)
        self._translator_obj = None

    @property
    def model_dirs(self):
        return [self.dir]

    def load(self):
        self._translator_obj = self._translator(self.dir)
        self._source = spm.SentencePieceProcessor(
            model_file=os.path.join(self.dir, "source.spm"))
        self._target = spm.SentencePieceProcessor(
            model_file=os.path.join(self.dir, "target.spm"))
        return self

    def translate(self, texts):
        if self._translator_obj is None:
            self.load()
        batches = [self._source.encode(text, out_type=str) for text in texts]
        pieces = self._run(self._translator_obj, batches)
        return [self._target.decode(piece) for piece in pieces]


class NLLB(CT2Seq2Seq):
    """NLLB-200-distilled-600M (CC-BY-NC-4.0) as CTranslate2 int8."""

    name = "nllb"

    def __init__(self, models_dir, src, dst, model_name="nllb600", **kwargs):
        CT2Seq2Seq.__init__(self, **kwargs)
        self.dir = os.path.join(models_dir, model_name)
        if not os.path.isdir(self.dir):
            raise RuntimeError("nllb model not found: %s" % self.dir)
        self.src_code = NLLB_CODE[src]
        self.dst_code = NLLB_CODE[dst]
        self._translator_obj = None

    @property
    def model_dirs(self):
        return [self.dir]

    def load(self):
        self._translator_obj = self._translator(self.dir)
        self._sp = spm.SentencePieceProcessor(
            model_file=os.path.join(self.dir, "sentencepiece.bpe.model"))
        return self

    def translate(self, texts):
        if self._translator_obj is None:
            self.load()
        batches = [[self.src_code] + self._sp.encode(text, out_type=str)
                   for text in texts]
        pieces = self._run(self._translator_obj, batches, target_prefix=self.dst_code)
        return [self._sp.decode([tok for tok in piece if tok != self.dst_code])
                for piece in pieces]


class M2M100(CT2Seq2Seq):
    """M2M100-418M (MIT) as CTranslate2 int8."""

    name = "m2m100"

    def __init__(self, models_dir, src, dst, model_name="m2m100", **kwargs):
        CT2Seq2Seq.__init__(self, **kwargs)
        self.dir = os.path.join(models_dir, model_name)
        if not os.path.isdir(self.dir):
            raise RuntimeError("m2m100 model not found: %s" % self.dir)
        self.src_code = M2M_CODE[src]
        self.dst_code = M2M_CODE[dst]
        self._translator_obj = None

    @property
    def model_dirs(self):
        return [self.dir]

    def load(self):
        self._translator_obj = self._translator(self.dir)
        self._sp = spm.SentencePieceProcessor(
            model_file=os.path.join(self.dir, "sentencepiece.bpe.model"))
        return self

    def translate(self, texts):
        if self._translator_obj is None:
            self.load()
        batches = [[self.src_code] + self._sp.encode(text, out_type=str)
                   for text in texts]
        pieces = self._run(self._translator_obj, batches, target_prefix=self.dst_code)
        return [self._sp.decode([tok for tok in piece if tok != self.dst_code])
                for piece in pieces]


class HyMT3(object):
    """Hy-MT3-1.8B GGUF behind llama-server on localhost.

    The app starts the same binary itself (hymt3.py); here we only talk to an
    already running OpenAI-compatible endpoint, because the benchmark box has
    no Windows build of llama-server.
    """

    name = "hymt3"

    def __init__(self, models_dir, src, dst, endpoint="http://127.0.0.1:8081",
                 batch_size=1, **kwargs):
        self.endpoint = endpoint.rstrip("/")
        self.batch_size = batch_size
        self.src, self.dst = src, dst

    @property
    def model_dirs(self):
        return []

    def translate(self, texts):
        prompt = (
            "Translate the following segment into %s, without additional "
            "explanation or commentary:\n\n" % self.dst
        )
        out = []
        for text in texts:
            body = json.dumps({
                "messages": [{"role": "user", "content": prompt + text}],
                "temperature": 0.0,
                "max_tokens": 512,
            }).encode("utf-8")
            request = urllib.request.Request(
                self.endpoint + "/v1/chat/completions", data=body,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=300) as response:
                data = json.loads(response.read().decode("utf-8"))
            out.append(data["choices"][0]["message"]["content"].strip())
        return out


class HyMT3Local(object):
    """Hy-MT3-1.8B GGUF through llama-cpp-python on this machine.

    Same weights and same prompt contract as the app's llama-server path; used
    here because the benchmark box has no Windows build of llama-server. The
    prompt follows the vendor's documented template with the full language name
    (see translate.LANG_NAMES) - the bare-code form is what produced Persian
    for an Arabic target and is deliberately not reproduced here.
    """

    name = "hymt3"

    def __init__(self, models_dir, src, dst, model_name="Hy-MT3-1.8B-Q4_K_M.gguf",
                 batch_size=1, threads=1, max_tokens=160, **kwargs):
        self.path = os.path.join(models_dir, model_name)
        self.src, self.dst = src, dst
        self.batch_size = batch_size
        self.threads = threads
        self.max_tokens = max_tokens
        self._llm = None

    @property
    def model_dirs(self):
        return [self.path]

    def load(self):
        from llama_cpp import Llama
        self._llm = Llama(model_path=self.path, n_ctx=1024,
                          n_threads=self.threads, n_batch=64, verbose=False)
        return self

    def translate(self, texts):
        if self._llm is None:
            self.load()
        names = {"ar": "Arabic", "en": "English", "ja": "Japanese", "ko": "Korean"}
        target = names.get(self.dst, self.dst)
        out = []
        for text in texts:
            prompt = ("Translate the following text into %s. Note that you "
                      "should only output the translated result without any "
                      "additional explanation: %s" % (target, text))
            result = self._llm.create_chat_completion(
                messages=[{"role": "user", "content": prompt}],
                temperature=0, max_tokens=self.max_tokens)
            out.append(result["choices"][0]["message"]["content"].strip())
        return out


class Qwen3Local(object):
    """Qwen3-1.7B-Instruct (Apache-2.0) through llama-cpp-python.

    The instruction-tuned class: a general chat model asked to translate, with
    thinking disabled (Qwen3 turns it on by default, and thinking tokens would
    be both slow and off-task for subtitles).
    """

    name = "qwen"

    def __init__(self, models_dir, src, dst, model_name="Qwen3-1.7B-Q4_K_M.gguf",
                 batch_size=1, threads=1, max_tokens=200, **kwargs):
        self.path = os.path.join(models_dir, model_name)
        self.src, self.dst = src, dst
        self.batch_size = batch_size
        self.threads = threads
        self.max_tokens = max_tokens
        self._llm = None

    @property
    def model_dirs(self):
        return [self.path]

    def load(self):
        from llama_cpp import Llama
        self._llm = Llama(model_path=self.path, n_ctx=1024,
                          n_threads=self.threads, n_batch=64, verbose=False)
        return self

    def translate(self, texts):
        if self._llm is None:
            self.load()
        names = {"ar": "Arabic", "en": "English", "ja": "Japanese", "ko": "Korean"}
        target = names.get(self.dst, self.dst)
        out = []
        for text in texts:
            prompt = ("Translate the following subtitle line into %s. Reply with "
                      "the translation only, as one line, with no explanation. "
                      "Preserve names, numbers and punctuation. /no_think\n\n%s"
                      % (target, text))
            result = self._llm.create_chat_completion(
                messages=[{"role": "user", "content": prompt}],
                temperature=0, max_tokens=self.max_tokens)
            out.append(result["choices"][0]["message"]["content"].strip())
        return out


BUILDERS = {
    "argos": Argos,
    "opus": OpusMT,
    "nllb": NLLB,
    "m2m100": M2M100,
    "hymt3": HyMT3Local,
    "qwen": Qwen3Local,
}


def build(engine, models_dir, src, dst, **kwargs):
    if engine not in BUILDERS:
        raise SystemExit("unknown engine %r (have: %s)" % (engine, ", ".join(sorted(BUILDERS))))
    return BUILDERS[engine](models_dir, src, dst, **kwargs)

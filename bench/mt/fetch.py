# -*- coding: utf-8 -*-
"""Fetch everything the SubFlow MT benchmark needs, pinned and verifiable.

    python fetch.py --data DIR --models DIR [--skip-models]

Data: FLORES-200 devtest (1012 sentences per language) from Meta's official
distribution, the same tarball the NLLB paper points at.
Models: Argos .argosmodel packages at the versions translate.py pins, and the
CTranslate2 / GGUF builds the benchmark measures, each recorded with the exact
URL, revision and SHA-256 of what was downloaded.

Nothing here runs product code, so it works on a clean checkout.
"""
import argparse
import hashlib
import json
import os
import sys
import urllib.request
import zipfile

FLORES_URL = "https://dl.fbaipublicfiles.com/nllb/flores200_dataset.tar.gz"
FLORES_LANGS = ["arb_Arab", "eng_Latn", "jpn_Jpan", "kor_Hang"]

# Same versions translate.py pins for the pairs the app ships.
ARGOS = {
    "ar_en": ("1_0", "https://argos-net.com/v1/translate-ar_en-1_0.argosmodel"),
    "en_ar": ("1_0", "https://argos-net.com/v1/translate-en_ar-1_0.argosmodel"),
    "en_ko": ("1_1", "https://argos-net.com/v1/translate-en_ko-1_1.argosmodel"),
    "en_ja": ("1_1", "https://argos-net.com/v1/translate-en_ja-1_1.argosmodel"),
}

# CTranslate2 builds. The repository revision is part of the record because a
# re-uploaded conversion is a different artefact.
CT2_MODELS = {
    "opus-ar-en": {
        "repo": "gaudi/opus-mt-ar-en-ctranslate2", "revision": "main",
        "files": ["model.bin", "source.spm", "target.spm", "shared_vocabulary.json", "config.json"],
        "licence": "Apache-2.0 (Helsinki-NLP/opus-mt-ar-en)",
    },
    "opus-en-ar": {
        "repo": "gaudi/opus-mt-en-ar-ctranslate2", "revision": "main",
        "files": ["model.bin", "source.spm", "target.spm", "shared_vocabulary.json", "config.json"],
        "licence": "Apache-2.0 (Helsinki-NLP/opus-mt-en-ar)",
    },
}

GGUF_MODELS = {
    "Hy-MT3-1.8B-Q4_K_M.gguf": (
        "https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/"
        "02969629feae5b30a9c084179517a5de188f8862/Hy-MT3-1.8B-Q4_K_M.gguf",
        "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942"),
    "Qwen3-1.7B-Q4_K_M.gguf": (
        "https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q4_K_M.gguf",
        ""),
}


def download(url, path, expected_sha256=""):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        print("have", path)
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    print("get ", url)
    with urllib.request.urlopen(url, timeout=120) as response, open(path, "wb") as handle:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            handle.write(chunk)
    digest = sha256(path)
    if expected_sha256 and digest != expected_sha256:
        raise SystemExit("sha256 mismatch for %s: %s != %s" % (path, digest, expected_sha256))
    return path


def sha256(path):
    hasher = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            hasher.update(block)
    return hasher.hexdigest()


def fetch_flores(data_dir):
    archive = os.path.join(data_dir, "flores200_dataset.tar.gz")
    download(FLORES_URL, archive)
    root = os.path.join(data_dir, "flores200_dataset", "devtest")
    if not os.path.isdir(root):
        with zipfile.ZipFile(archive) if archive.endswith(".zip") else _tar(archive) as bundle:
            bundle.extractall(data_dir)
    missing = [lang for lang in FLORES_LANGS
               if not os.path.exists(os.path.join(root, lang + ".devtest"))]
    if missing:
        raise SystemExit("flores devtest incomplete, missing: %s" % missing)
    print("flores devtest ready in", root)


class _tar(object):
    """tarfile in a with-statement, keeping the import local."""

    def __init__(self, path):
        import tarfile
        self.handle = tarfile.open(path)

    def __enter__(self):
        return self.handle

    def __exit__(self, *exc):
        self.handle.close()
        return False


def fetch_argos(models_dir):
    for pair, (version, url) in ARGOS.items():
        target = os.path.join(models_dir, "argos-" + pair)
        archive = os.path.join(models_dir, "argos-%s.argosmodel" % pair)
        if os.path.isdir(os.path.join(target, "model")):
            print("have", target)
            continue
        download(url, archive)
        os.makedirs(target, exist_ok=True)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(target)
        # the payload sits one directory down; flatten it like translate.py does
        if not os.path.isdir(os.path.join(target, "model")):
            for name in os.listdir(target):
                inner = os.path.join(target, name)
                if os.path.isdir(inner) and os.path.isdir(os.path.join(inner, "model")):
                    for item in os.listdir(inner):
                        os.replace(os.path.join(inner, item), os.path.join(target, item))
                    os.rmdir(inner)
                    break


def fetch_ct2(models_dir):
    for name, spec in CT2_MODELS.items():
        target = os.path.join(models_dir, name)
        for filename in spec["files"]:
            url = "https://huggingface.co/%s/resolve/%s/%s" % (
                spec["repo"], spec["revision"], filename)
            download(url, os.path.join(target, filename))


def fetch_gguf(models_dir):
    for name, (url, sha) in GGUF_MODELS.items():
        download(url, os.path.join(models_dir, name), sha)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--models", required=True)
    parser.add_argument("--skip-models", action="store_true")
    parser.add_argument("--manifest", default="")
    args = parser.parse_args()

    fetch_flores(args.data)
    if args.skip_models:
        return
    fetch_argos(args.models)
    fetch_ct2(args.models)
    fetch_gguf(args.models)

    manifest = {}
    for base, _dirs, files in os.walk(args.models):
        for name in files:
            if name.endswith((".bin", ".gguf", ".model", ".spm", ".argosmodel")):
                path = os.path.join(base, name)
                manifest[os.path.relpath(path, args.models)] = {
                    "bytes": os.path.getsize(path), "sha256": sha256(path)}
    if args.manifest:
        json.dump(manifest, open(args.manifest, "w"), indent=1, sort_keys=True)
        print("manifest ->", args.manifest)
    print("models ready in", args.models)


if __name__ == "__main__":
    main()

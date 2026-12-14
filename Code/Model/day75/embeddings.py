"""Encode caption text locally using a frozen Sentence Transformer."""
from importlib.metadata import PackageNotFoundError, version
from time import monotonic

import numpy as np
import pandas as pd


DEFAULT_ENCODER = "sentence-transformers/all-MiniLM-L6-v2"


def dependency_versions():
    packages = {}
    for name in ("torch", "transformers", "sentence-transformers"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = "missing"
    return ", ".join(f"{name}={value}" for name, value in packages.items())


def load_sentence_encoder(model_name, device):
    versions = dependency_versions()
    print(f"Checking sentence encoder environment ({versions})", flush=True)
    try:
        import torch
        from transformers.utils import is_torch_available

        if not is_torch_available():
            raise RuntimeError("Transformers does not recognize this PyTorch installation as usable")
        from sentence_transformers import SentenceTransformer
    except (ImportError, OSError, RuntimeError, AttributeError, NameError) as error:
        raise SystemExit(
            f"Unable to import the sentence encoder ({versions}). "
            f"{type(error).__name__}: {error}. See Code/Model/day75/ENCODER_SETUP.md."
        ) from None

    print(f"Loading Sentence Transformer {model_name} on {device}", flush=True)
    try:
        model = SentenceTransformer(model_name, device=device, trust_remote_code=False)
        probe = pd.DataFrame({"youtube_id": ["preflight"], "caption": ["Encoder preflight check."]})
        encoded = embed_captions(probe, model, lambda *_: None)
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError, NameError) as error:
        raise SystemExit(
            f"Unable to load or run the sentence encoder ({versions}; torch runtime {torch.__version__}). "
            f"{type(error).__name__}: {error}. See Code/Model/day75/ENCODER_SETUP.md."
        ) from None
    dimension = len(encoded.columns) - len(probe.columns)
    print(f"Sentence encoder ready · {dimension} dimensions", flush=True)
    return model


def embed_captions(content, model, progress):
    captions = content.loc[content["caption"].ne(""), ["youtube_id", "caption"]]
    if captions.empty:
        raise ValueError("No usable transcripts for sentence embedding.")
    tokenizer = model.tokenizer
    if model.max_seq_length is None:
        raise ValueError("The sentence encoder must define a maximum input sequence length.")
    budget = min(192, model.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False))
    if budget < 1:
        raise ValueError("The sentence encoder has no usable token budget.")

    vectors = []
    progress("captions_embedded", 0, len(captions))
    next_update = monotonic() + 15
    # Batch several videos so the encoder can pack similarly sized chunks together.
    for start in range(0, len(captions), 16):
        texts = captions["caption"].iloc[start:start + 16].tolist()
        chunks, weights, spans = [], [], []
        for tokens in tokenizer(texts, add_special_tokens=False, truncation=False)["input_ids"]:
            if not tokens:
                raise ValueError("The sentence encoder returned no tokens for a usable transcript.")
            begin = len(chunks)
            for index in range(0, len(tokens), budget):
                chunk = tokens[index:index + budget]
                chunks.append(tokenizer.decode(chunk, skip_special_tokens=True))
                weights.append(len(chunk))
            spans.append(slice(begin, len(chunks)))
        encoded = model.encode(chunks, batch_size=32, show_progress_bar=False,
                               normalize_embeddings=True, convert_to_numpy=True)
        if encoded.ndim != 2 or encoded.shape[0] != len(chunks) or not encoded.shape[1]:
            raise ValueError("The encoder did not return one nonempty vector per caption chunk.")
        if not np.isfinite(encoded).all():
            raise ValueError("The encoder returned non-finite embeddings.")
        vectors.extend(np.average(encoded[span], weights=weights[span], axis=0) for span in spans)
        if len(vectors) == len(captions) or monotonic() >= next_update:
            progress("captions_embedded", len(vectors), len(captions))
            next_update = monotonic() + 15

    columns = [f"embed_{index}" for index in range(len(vectors[0]))]
    embeddings = pd.DataFrame(vectors, index=captions.index, columns=columns)
    return pd.concat([content, embeddings], axis=1)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Load the encoder and encode a preflight caption.")
    parser.add_argument("--sentence-model", default=DEFAULT_ENCODER)
    parser.add_argument("--sentence-device", default="cpu")
    options = parser.parse_args()
    load_sentence_encoder(options.sentence_model, options.sentence_device)

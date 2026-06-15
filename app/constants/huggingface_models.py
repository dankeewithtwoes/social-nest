"""Hugging Face model routing configuration."""

from __future__ import annotations

HF_IMAGE_GENERATION_MODEL = "black-forest-labs/FLUX.1-schnell"
HF_IMAGE_PROVIDER = "huggingface_flux_schnell"
HF_IMAGE_ENDPOINT = f"https://router.huggingface.co/hf-inference/models/{HF_IMAGE_GENERATION_MODEL}"

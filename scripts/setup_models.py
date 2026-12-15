"""Register model providers in TrueForge from .env (alternative to Settings -> Models in the UI).
Anthropic (ANTHROPIC_API_KEY) and/or an OpenAI-compatible endpoint such as Azure AI Foundry
(AZURE_FOUNDRY_API_KEY, AZURE_FOUNDRY_ENDPOINT, AZURE_FOUNDRY_MODEL). Keys stay in TrueForge; never printed.
Usage: python scripts/setup_models.py [--grok-only | --haiku-only]"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from setup_agent import load_env  # noqa: E402
from trueforge_sdk import TrueForge  # noqa: E402
from trueforge_sdk import types as T  # noqa: E402

ANTHROPIC_MODELS = ["claude-sonnet-5-5", "claude-haiku-5-5"]


def register_grok(tf):
    key = os.getenv("XAI_API_KEY", "").strip()
    if not key:
        sys.exit("Set XAI_API_KEY in the local .env before registering Grok.")
    tf.settings.model_providers.create_or_update(manifest=T.CustomModelProvider(
        type="custom", name="claim-grok", base_url="https://api.x.ai/v1",
        auth=T.ModelProviderAuth(api_key=key),
        models=[T.ConfiguredModel(model_id="grok-4.7", name="grok-4-7",
                                  properties=T.ModelProperties(context_length=500000, max_output_tokens=8192))]))
    print("Registered claim-grok/grok-4-7")


def register_haiku(tf):
    key = os.getenv("TRUEFOUNDRY_API_KEY", "").strip()
    if not key:
        sys.exit("Set TRUEFOUNDRY_API_KEY in the local .env before registering Haiku.")
    tf.settings.model_providers.create_or_update(manifest=T.CustomModelProvider(
        type="custom", name="claim-tfy", base_url="https://gateway.truefoundry.ai",
        auth=T.ModelProviderAuth(api_key=key),
        models=[T.ConfiguredModel(model_id="tfy-managed/claude-haiku-4-5-20251001", name="haiku-4-5",
                                  properties=T.ModelProperties(context_length=200000, max_output_tokens=8192))]))
    print("Registered claim-tfy/haiku-4-5")


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--grok-only", action="store_true", help="Leave other providers unchanged")
    group.add_argument("--haiku-only", action="store_true", help="Leave other providers unchanged")
    args = parser.parse_args()
    load_env()
    tf = TrueForge(base_url=os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790"), token=os.getenv("TRUEFORGE_TOKEN") or None, timeout=60)
    if args.haiku_only or (not args.grok_only and os.getenv("TRUEFOUNDRY_API_KEY")):
        register_haiku(tf)
    if args.haiku_only:
        return
    if args.grok_only or os.getenv("XAI_API_KEY"):
        register_grok(tf)
    if args.grok_only:
        return
    catalog = {p.type: p for p in tf.catalogs.model_providers.list().data if hasattr(p, "type")}
    if os.getenv("ANTHROPIC_API_KEY"):
        preset = {m.model_id: m for m in catalog["anthropic"].models}
        tf.settings.model_providers.create_or_update(manifest=T.AnthropicModelProvider(
            type="anthropic", auth=T.ModelProviderAuth(api_key=os.environ["ANTHROPIC_API_KEY"]),
            models=[T.ConfiguredModel(**preset[m].model_dump()) for m in ANTHROPIC_MODELS]))
        print("anthropic:", ", ".join(ANTHROPIC_MODELS))
    if os.getenv("AZURE_FOUNDRY_API_KEY") and os.getenv("AZURE_FOUNDRY_ENDPOINT"):
        dep = os.getenv("AZURE_FOUNDRY_MODEL", "")
        tf.settings.model_providers.create_or_update(manifest=T.CustomModelProvider(
            type="custom", name="azure-foundry", base_url=os.environ["AZURE_FOUNDRY_ENDPOINT"],
            auth=T.ModelProviderAuth(api_key=os.environ["AZURE_FOUNDRY_API_KEY"]),
            models=[T.ConfiguredModel(model_id=dep, name=dep.lower().replace(".", "-"),
                                      properties=T.ModelProperties(context_length=128000, max_output_tokens=8192))]))
        print("azure-foundry:", dep.lower().replace(".", "-"))
    print("models now available:", [m.id if hasattr(m, "id") else m for m in tf.models.list().data])


if __name__ == "__main__":
    main()

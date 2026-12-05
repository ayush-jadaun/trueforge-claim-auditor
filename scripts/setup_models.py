"""Register model providers in TrueForge from .env (alternative to Settings -> Models in the UI).
Anthropic (ANTHROPIC_API_KEY) and/or an OpenAI-compatible endpoint such as Azure AI Foundry
(AZURE_FOUNDRY_API_KEY, AZURE_FOUNDRY_ENDPOINT, AZURE_FOUNDRY_MODEL). Keys stay in TrueForge; never printed.
Usage: python scripts/setup_models.py"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from setup_agent import load_env  # noqa: E402
from trueforge_sdk import TrueForge  # noqa: E402
from trueforge_sdk import types as T  # noqa: E402

ANTHROPIC_MODELS = ["claude-sonnet-5-5", "claude-haiku-5-5"]


def main():
    load_env()
    tf = TrueForge(base_url=os.getenv("TRUEFORGE_BASE_URL", "http://localhost:8790"), token=os.getenv("TRUEFORGE_TOKEN") or None, timeout=60)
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

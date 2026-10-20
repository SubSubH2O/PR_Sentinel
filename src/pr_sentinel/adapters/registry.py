from pathlib import Path
from typing import Optional
import yaml
from pydantic import BaseModel, ConfigDict, Field

LANGUAGES_DIR = Path(__file__).parent / "languages"


class LanguageAdapter(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    language: str
    extensions: list[str] = Field(default_factory=list)
    test_file_patterns: list[str] = Field(alias="testFilePatterns", default_factory=list)
    skip_markers: list[str] = Field(alias="skipMarkers", default_factory=list)
    assertion_patterns: list[str] = Field(alias="assertionPatterns", default_factory=list)
    mock_patterns: list[str] = Field(alias="mockPatterns", default_factory=list)
    supports: list[str] = Field(default_factory=list)
    logic_node_types: list[str] = Field(alias="logicNodeTypes", default_factory=list)
    public_definition_patterns: list[str] = Field(alias="publicDefinitionPatterns", default_factory=list)


def load_all_adapters() -> dict[str, LanguageAdapter]:
    """Scan all adapter.yml files and return a dict keyed by language name."""
    adapters: dict[str, LanguageAdapter] = {}
    if not LANGUAGES_DIR.exists():
        return adapters

    for lang_folder in LANGUAGES_DIR.iterdir():
        adapter_file = lang_folder / "adapter.yml"
        if adapter_file.is_file():
            with open(adapter_file, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
                adapter = LanguageAdapter(**data)
                adapters[adapter.language] = adapter

    return adapters


# Loaded once in memory
ADAPTERS = load_all_adapters()


def detect_language(path: str) -> str:
    """Detect language from file path extension. Returns 'unknown' if not found."""
    suffix = Path(path).suffix.lower()
    if not suffix:
        return "unknown"

    for lang, adapter in ADAPTERS.items():
        if suffix in [ext.lower() for ext in adapter.extensions]:
            return lang

    return "unknown"


def get_adapter(language: str) -> Optional[LanguageAdapter]:
    """Get adapter by language name."""
    return ADAPTERS.get(language)


def get_adapter_for_path(path: str) -> Optional[LanguageAdapter]:
    """Detect language and return its adapter, or None if unsupported."""
    lang = detect_language(path)
    return get_adapter(lang)
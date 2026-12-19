"""Settings: the defaults, overlaid with ~/.config/hark/config.toml."""
import shutil
import tomllib
from pathlib import Path

DEFAULT = Path(__file__).with_name("default_config.toml")
USER = Path.home() / ".config" / "hark" / "config.toml"


def load(path: Path = USER) -> dict:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DEFAULT, path)
    base = tomllib.loads(DEFAULT.read_text())
    user = tomllib.loads(path.read_text())
    # A section you write replaces single keys, so deleted keys fall back to
    # defaults. Word lists are yours alone: deleting an entry really deletes it.
    cfg = {name: {**base[name], **user.get(name, {})}
           for name in ("keys", "speech", "output", "llm")}
    for name in ("dictionary", "snippets", "styles"):
        cfg[name] = user.get(name, {})
    return cfg

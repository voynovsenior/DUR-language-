"""Versioned stable build inputs. Neither version's policy grants publication rights."""
from dataclasses import dataclass

import preflight214 as previous


@dataclass(frozen=True)
class StableTarget:
    version: str

    @property
    def compiler_version(self):
        return "DUR Next " + self.version

    @property
    def normative(self):
        return f"docs/specification/DUR-{self.version}-stable-rules.json"

    def workflow(self, name):
        return f".github/workflows/{self.version}-stable-{name}.yml"

    def asset_name(self, variant):
        return f"DUR-Next-{self.version}-{variant}.zip"

    def inspect_zip(self, raw, variant):
        if self.version == previous.VERSION:
            return previous.verify_asset(raw, variant)
        return previous.verify_asset(raw, variant, version=self.version)


VERSION_CHOICES = ("2.1.4", "2.1.5")


def target(version):
    previous.need(version in VERSION_CHOICES, "unsupported stable candidate")
    return StableTarget(version)


def verify_asset(raw, variant):
    """Verify an exact 2.1.5 asset independently of previous release names."""
    return target("2.1.5").inspect_zip(raw, variant)

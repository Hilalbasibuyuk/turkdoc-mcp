import fnmatch
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from turkdoc_mcp.retrieval.bm25_index import turkish_lower

logger = logging.getLogger(__name__)

PolicyAction = Literal["allow", "mask_pii", "deny"]
VALID_ACTIONS: frozenset[str] = frozenset({"allow", "mask_pii", "deny"})


@dataclass(slots=True)
class PolicyRule:
    pattern: str
    action: PolicyAction
    reason: str = ""


@dataclass(slots=True)
class PolicyDecision:
    action: PolicyAction
    matched_pattern: str
    reason: str


class PolicyEngine:
    """YAML tabanli klasor/dosya erisim politikasi motoru (ilk eslesen kural gecerlidir)."""

    def __init__(
        self,
        rules: list[PolicyRule] | None = None,
        default_action: PolicyAction = "mask_pii",
    ) -> None:
        if default_action not in VALID_ACTIONS:
            raise ValueError(f"Gecersiz varsayilan politika: {default_action}")
        self._rules = rules or []
        self._default_action: PolicyAction = default_action

    @classmethod
    def from_yaml(
        cls,
        policy_path: Path | None,
        default_action: PolicyAction = "mask_pii",
    ) -> "PolicyEngine":
        if policy_path is None or not policy_path.exists():
            logger.info(
                "Politika dosyasi kullanilmiyor; varsayilan mod: %s", default_action
            )
            return cls(rules=[], default_action=default_action)

        raw = yaml.safe_load(policy_path.read_text(encoding="utf-8-sig")) or {}
        file_default = raw.get("default_action", default_action)
        if file_default not in VALID_ACTIONS:
            raise ValueError(f"policy.yaml icinde gecersiz default_action: {file_default}")

        parsed_rules: list[PolicyRule] = []
        for entry in raw.get("rules", []):
            pattern = str(entry["pattern"]).replace("\\", "/").strip()
            action = str(entry["action"]).strip().lower()
            reason = str(entry.get("reason", "")).strip()
            if action not in VALID_ACTIONS:
                raise ValueError(f"Gecersiz kural aksiyonu '{action}' ({pattern})")
            parsed_rules.append(PolicyRule(pattern=pattern, action=action, reason=reason))

        logger.info("%d erisim kurali yuklendi: %s", len(parsed_rules), policy_path)
        return cls(rules=parsed_rules, default_action=file_default)

    def evaluate(self, rel_path: str) -> PolicyDecision:
        normalized = turkish_lower(rel_path.replace("\\", "/").lstrip("./"))
        for rule in self._rules:
            pattern = turkish_lower(rule.pattern.lstrip("./"))
            if fnmatch.fnmatchcase(normalized, pattern):
                return PolicyDecision(
                    action=rule.action,
                    matched_pattern=rule.pattern,
                    reason=rule.reason or f"Eslesen kural: {rule.pattern}",
                )
        return PolicyDecision(
            action=self._default_action,
            matched_pattern="<default>",
            reason="Varsayilan gizlilik politikasi",
        )
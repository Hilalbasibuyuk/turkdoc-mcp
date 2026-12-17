import json
from pathlib import Path

from turkdoc_mcp.setup_wizard import (
    build_mcp_entry,
    ensure_policy_file,
    remove_mcp_config,
    upsert_mcp_config,
)


def test_upsert_creates_backup_and_preserves_existing_servers(tmp_path: Path) -> None:
    cfg = tmp_path / "claude_desktop_config.json"
    existing = {
        "mcpServers": {
            "other-tool": {"command": "npx", "args": ["other-mcp"]},
        }
    }
    # Windows UTF-8 BOM senaryosunu da test et
    cfg.write_text("\ufeff" + json.dumps(existing), encoding="utf-8")

    policy = ensure_policy_file(tmp_path / "policy.yaml")
    entry = build_mcp_entry(
        docs_dir=tmp_path / "docs",
        data_dir=tmp_path / ".turkdoc_data",
        policy_path=policy,
    )

    backup = upsert_mcp_config(cfg, entry)
    assert backup is not None and backup.exists()

    updated = json.loads(cfg.read_text(encoding="utf-8"))
    assert "other-tool" in updated["mcpServers"]
    assert "turkdoc" in updated["mcpServers"]
    assert "serve" in updated["mcpServers"]["turkdoc"]["args"]

    # Kaldirma (uninstall) testi
    assert remove_mcp_config(cfg) is True
    after_remove = json.loads(cfg.read_text(encoding="utf-8"))
    assert "turkdoc" not in after_remove["mcpServers"]
    assert "other-tool" in after_remove["mcpServers"]
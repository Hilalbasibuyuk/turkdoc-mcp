from pathlib import Path

from turkdoc_mcp.security import AuditLogger, PolicyEngine, TurkishPIIRedactor
from turkdoc_mcp.security.redactor import is_valid_tckn, is_valid_tr_iban


def test_kvkk_redactor_validates_checksums() -> None:
    assert is_valid_tckn("10000000146") is True
    assert is_valid_tckn("12345678901") is False
    assert is_valid_tr_iban("TR33 0006 1005 1978 6457 8413 26") is True

    raw = (
        "TC: 10000000146, BelgeNo: 12345678901, "
        "IBAN: TR33 0006 1005 1978 6457 8413 26, Mail: test@ornek.com"
    )
    res = TurkishPIIRedactor().redact(raw)

    assert "<TCKN_1>" in res.text
    assert "<IBAN_1>" in res.text
    assert "<EMAIL_1>" in res.text
    assert "12345678901" in res.text  # Gecersiz TCKN (belge no) bozulmamali
    assert res.counts == {"IBAN": 1, "EMAIL": 1, "TCKN": 1}


def test_policy_engine_and_audit_scorecard(tmp_path: Path) -> None:
    policy_path = tmp_path / "policy.yaml"
    policy_path.write_text(
        "default_action: mask_pii\n"
        "rules:\n"
        "  - pattern: 'ik/bordrolar/*'\n"
        "    action: deny\n"
        "  - pattern: 'kamu/*'\n"
        "    action: allow\n",
        encoding="utf-8",
    )

    engine = PolicyEngine.from_yaml(policy_path)
    assert engine.evaluate("ik/bordrolar/ocak.pdf").action == "deny"
    assert engine.evaluate("kamu/kvkk.pdf").action == "allow"
    assert engine.evaluate("sozlesmeler/a.pdf").action == "mask_pii"

    audit = AuditLogger(tmp_path / "audit.db")
    try:
        audit.log_event(
            tool_name="search_documents",
            query="bordro",
            accessed_files=["sozlesmeler/a.pdf"],
            blocked_files=["ik/bordrolar/ocak.pdf"],
            pii_counts={"TCKN": 2},
            status="partial",
            latency_ms=14.5,
        )
        card = audit.build_scorecard(days=30)
        assert card.total_calls == 1
        assert card.blocked_calls == 1
        assert card.total_pii_masked == 2
        assert card.grade == "D"
        md = AuditLogger.format_markdown(card)
        assert "Ajan Guvenlik ve Denetim Karnesi" in md
    finally:
        audit.close()
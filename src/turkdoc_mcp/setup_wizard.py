import json
import os
import platform
import shutil
import sys
import webbrowser
from pathlib import Path
from typing import Literal

ClientTarget = Literal["claude", "cursor"]
TargetSelection = Literal["claude", "cursor", "both"]

BILGE_MODEL_URL = "https://huggingface.co/BILGEM-AI/Bilge-embedding-1B"
HF_TOKEN_URL = "https://huggingface.co/settings/tokens"

DEFAULT_POLICY_YAML = """default_action: mask_pii

rules:
  - pattern: "ik/bordrolar/*"
    action: deny
    reason: "Maas ve bordro belgelerine ajan erisimi kapali"

  - pattern: "gizli/*"
    action: deny
    reason: "Gizli klasor erisime kapali"

  - pattern: "kamu/*"
    action: allow
    reason: "Kamuya acik mevzuat ve rehberler maskeleme gerektirmez"

  - pattern: "sozlesmeler/*"
    action: mask_pii
    reason: "Sozlesmelerdeki kisisel veriler dis LLM'e cikmadan maskelenir"
"""


def get_client_config_path(client: ClientTarget) -> Path:
    """Isletim sistemine gore Claude Desktop veya Cursor MCP ayar yolunu dondurur."""
    if client == "cursor":
        return Path.home() / ".cursor" / "mcp.json"

    system = platform.system()
    if system == "Windows":
        appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return appdata / "Claude" / "claude_desktop_config.json"
    if system == "Darwin":
        return (
            Path.home()
            / "Library"
            / "Application Support"
            / "Claude"
            / "claude_desktop_config.json"
        )
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def resolve_server_command() -> tuple[str, list[str]]:
    """Aktif ortamdaki turkdoc-mcp calistirilabilir dosyasini bulur."""
    exe_name = "turkdoc-mcp.exe" if platform.system() == "Windows" else "turkdoc-mcp"
    venv_exe = Path(sys.executable).resolve().parent / exe_name
    if venv_exe.exists():
        return str(venv_exe).replace("\\", "/"), []

    found = shutil.which(exe_name)
    if found:
        return str(Path(found).resolve()).replace("\\", "/"), []

    return str(Path(sys.executable).resolve()).replace("\\", "/"), ["-m", "turkdoc_mcp.cli"]


def build_mcp_entry(
    docs_dir: Path,
    data_dir: Path,
    policy_path: Path | None = None,
    idle_timeout_sec: int = 300,
    batch_size: int = 4,
) -> dict:
    """Claude Desktop ve Cursor uyumlu mcpServers kaydini olusturur."""
    command, prefix_args = resolve_server_command()
    args = [
        *prefix_args,
        "serve",
        "--docs-dir",
        str(docs_dir.resolve()).replace("\\", "/"),
        "--data-dir",
        str(data_dir.resolve()).replace("\\", "/"),
    ]
    if policy_path is not None:
        args.extend(["--policy", str(policy_path.resolve()).replace("\\", "/")])

    return {
        "command": command,
        "args": args,
        "env": {
            "TURKDOC_IDLE_TIMEOUT_SEC": str(idle_timeout_sec),
            "TURKDOC_BATCH_SIZE": str(batch_size),
        },
    }


def upsert_mcp_config(
    config_path: Path,
    entry: dict,
    server_name: str = "turkdoc",
) -> Path | None:
    """Mevcut MCP ayarini yedekleyerek turkdoc kaydini guvenle ekler/gunceller."""
    config_path.parent.mkdir(parents=True, exist_ok=True)
    backup_path: Path | None = None
    data: dict = {}

    if config_path.exists():
        raw_text = config_path.read_text(encoding="utf-8-sig").strip()
        if raw_text:
            try:
                parsed = json.loads(raw_text)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Mevcut ayar dosyasi gecerli JSON degil: {config_path} ({exc})"
                ) from exc
            if not isinstance(parsed, dict):
                raise ValueError(f"Beklenmeyen JSON kok yapisi: {config_path}")
            data = parsed

        backup_path = config_path.with_suffix(config_path.suffix + ".bak")
        shutil.copy2(config_path, backup_path)

    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise TypeError(f"'mcpServers' alani nesne (dict) olmali: {config_path}")

    servers[server_name] = entry
    config_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return backup_path


def remove_mcp_config(config_path: Path, server_name: str = "turkdoc") -> bool:
    """turkdoc kaydini mevcut MCP ayar dosyasindan guvenle kaldirir."""
    if not config_path.exists():
        return False
    raw_text = config_path.read_text(encoding="utf-8-sig").strip()
    if not raw_text:
        return False

    data = json.loads(raw_text)
    servers = data.get("mcpServers")
    if not isinstance(servers, dict) or server_name not in servers:
        return False

    backup_path = config_path.with_suffix(config_path.suffix + ".bak")
    shutil.copy2(config_path, backup_path)
    del servers[server_name]
    config_path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return True


def ensure_policy_file(policy_path: Path) -> Path:
    """Politika dosyasi yoksa varsayilan KVKK koruma sablonunu olusturur."""
    resolved = policy_path.resolve()
    if not resolved.exists():
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(DEFAULT_POLICY_YAML, encoding="utf-8")
    return resolved


def has_hf_token() -> bool:
    """Hugging Face giris token'inin mevcut olup olmadigini kontrol eder."""
    if os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN"):
        return True
    hf_home = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
    token_file = hf_home / "token"
    return token_file.exists() and bool(token_file.read_text(encoding="utf-8").strip())


def _pick_folder_gui(initial_dir: Path) -> Path | None:
    """Destekleyen masaustu ortamlarinda yerel klasor secici penceresi acar."""
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askdirectory(
            title="turkdoc-mcp: Indekslenecek Turkce Dokuman Klasorunu Secin",
            initialdir=str(initial_dir if initial_dir.exists() else Path.home()),
        )
        root.destroy()
        return Path(selected) if selected else None
    except Exception: # noqa: BLE001
        return None


def _prompt_hf_login() -> None:
    if has_hf_token():
        print("[OK] Hugging Face giris bilgisi tespit edildi.")
        return

    print("\n--- 1. Adim: Bilge-embedding-1B Lisans ve Token ---")
    print("Bilge-embedding-1B acik agirlikli ancak lisans onayli bir modeldir.")
    print(f"1) Lisans onay sayfasi: {BILGE_MODEL_URL}")
    print(f"2) Read token olusturma: {HF_TOKEN_URL}")

    open_browser = input("Bu sayfalari tarayicida acalim mi? [E/h]: ").strip().lower()
    if open_browser in ("", "e", "evet", "y", "yes"):
        webbrowser.open(BILGE_MODEL_URL)
        webbrowser.open(HF_TOKEN_URL)

    token = input(
        "Hugging Face Read token'inizi yapistirin (simdilik atlamak icin Enter): "
    ).strip()
    if not token:
        print("[Bilgi] Token atlandi. Daha sonra 'huggingface-cli login' ile girebilirsiniz.")
        return

    try:
        from huggingface_hub import login

        login(token=token, add_to_git_credential=False)
        print("[OK] Hugging Face girisi kaydedildi.")
    except Exception as exc: # noqa: BLE001
        print(f"[Uyari] Token otomatik kaydedilemedi ({exc}).")
        print("Daha sonra terminalde 'huggingface-cli login' komutunu calistirabilirsiniz.")


def _select_targets(target: TargetSelection | None, interactive: bool) -> list[ClientTarget]:
    if target == "claude":
        return ["claude"]
    if target == "cursor":
        return ["cursor"]
    if target == "both":
        return ["claude", "cursor"]

    if not interactive:
        return ["claude"]

    print("\n--- Hangi Uygulamaya Baglansin? ---")
    print("  1) Claude Desktop")
    print("  2) Cursor")
    print("  3) Ikisi de (Claude Desktop + Cursor)")
    choice = input("Seciminiz [1/2/3, varsayilan 3]: ").strip() or "3"
    if choice == "1":
        return ["claude"]
    if choice == "2":
        return ["cursor"]
    return ["claude", "cursor"]


def _select_docs_dir(docs_dir: Path | None, interactive: bool) -> Path:
    if docs_dir is not None:
        resolved = docs_dir.expanduser().resolve()
        resolved.mkdir(parents=True, exist_ok=True)
        return resolved

    default_dir = (Path.cwd() / "docs").resolve()
    if not interactive:
        default_dir.mkdir(parents=True, exist_ok=True)
        return default_dir

    print("\n--- Dokuman Klasoru Secimi ---")
    print("Klasor secme penceresi aciliyor...")
    picked = _pick_folder_gui(default_dir)
    if picked is not None:
        print(f"[OK] Secilen klasor: {picked}")
        return picked.resolve()

    raw = input(f"Dokuman klasoru yolu [varsayilan: {default_dir}]: ").strip()
    chosen = Path(raw).expanduser().resolve() if raw else default_dir
    chosen.mkdir(parents=True, exist_ok=True)
    return chosen


def run_setup_wizard(
    target: TargetSelection | None = None,
    docs_dir: Path | None = None,
    data_dir: Path | None = None,
    policy_path: Path | None = None,
    interactive: bool = True,
    skip_index: bool = False,
    uninstall: bool = False,
) -> int:
    """Tek tik Claude Desktop / Cursor kurulum ve kaldirma sihirbazi."""
    print("=" * 64)
    print("  turkdoc-mcp | Tek Tik Claude Desktop & Cursor Kurulum Sihirbazi")
    print("=" * 64)

    targets = _select_targets(target, interactive=interactive)

    if uninstall:
        for client in targets:
            cfg = get_client_config_path(client)
            removed = remove_mcp_config(cfg)
            label = "Claude Desktop" if client == "claude" else "Cursor"
            if removed:
                print(f"[OK] {label} baglantisi kaldirildi ({cfg})")
            else:
                print(f"[Bilgi] {label} icinde turkdoc kaydi bulunamadi ({cfg})")
        return 0

    if interactive:
        _prompt_hf_login()

    chosen_docs = _select_docs_dir(docs_dir, interactive=interactive)
    chosen_data = (data_dir or (chosen_docs.parent / ".turkdoc_data")).expanduser().resolve()
    chosen_data.mkdir(parents=True, exist_ok=True)

    default_policy = policy_path or (Path.cwd() / "policy.example.yaml")
    if not default_policy.exists():
        default_policy = chosen_data / "policy.yaml"
    active_policy = ensure_policy_file(default_policy)

    entry = build_mcp_entry(
        docs_dir=chosen_docs,
        data_dir=chosen_data,
        policy_path=active_policy,
    )

    print("\n--- MCP Ayar Dosyalari Guncelleniyor ---")
    for client in targets:
        cfg_path = get_client_config_path(client)
        backup = upsert_mcp_config(cfg_path, entry)
        label = "Claude Desktop" if client == "claude" else "Cursor"
        print(f"[OK] {label} yapilandirildi -> {cfg_path}")
        if backup is not None:
            print(f"     Onceki ayar yedeklendi -> {backup}")

    should_index = not skip_index
    if interactive and should_index:
        ans = input("\nSecilen klasor simdi indekslensin mi? [E/h]: ").strip().lower()
        should_index = ans in ("", "e", "evet", "y", "yes")

    if should_index:
        print("\nIndeksleme baslatiliyor (ilk calistirmada Bilge modeli indirilebilir)...")
        from turkdoc_mcp.config import Settings, configure_logging
        from turkdoc_mcp.server import ServerRuntime

        settings = Settings(
            docs_dir=chosen_docs,
            data_dir=chosen_data,
            policy_file=active_policy,
        )
        configure_logging(settings.log_level)
        try:
            runtime = ServerRuntime.from_settings(settings)
        except RuntimeError as exc:
            if "already accessed by another instance" in str(exc):
                print(
                    "[Uyari] Veritabani su an acik olan Claude Desktop/Cursor tarafindan kullaniliyor.\n"
                    "        MCP ayar dosyaniz guncellendi; uygulamayi tamamen kapatip yeniden actiktan\n"
                    "        sonra sohbetten 'Belgelerimi indeksle' diyerek indekslemeyi baslatabilirsiniz."
                )
            else:
                raise
        else:
            try:
                report = runtime.engine.sync_folder()
                print(
                    f"[OK] Islenen: {report.processed_files} | Atlanan: {report.skipped_files} | "
                    f"Parca: {report.indexed_chunks} | Sure: {report.elapsed_sec} sn"
                )
            finally:
                runtime.close()

    print("\n" + "=" * 64)
    print("Kurulum tamamlandi!")
    print(f"- Dokuman klasoru : {chosen_docs}")
    print(f"- Gizlilik kurali : {active_policy}")
    print("Son adim: Claude Desktop ve/veya Cursor uygulamasini kapatip yeniden acin.")
    print("=" * 64)
    return 0
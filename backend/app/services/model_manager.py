from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
import gc
import logging
import os
from pathlib import Path
import re
import shutil
import threading
import zipfile

from fastapi import HTTPException, status

from app.config import BACKEND_DIR, Settings, get_settings

logger = logging.getLogger("omnilang.models")

# Keep Argos lightweight on CPU without forcing Stanza/SpaCy downloads
os.environ.setdefault("ARGOS_CHUNK_TYPE", "ARGOSTRANSLATE")

# Split Latin/Devanagari punctuation followed by whitespace OR CJK sentence terminators even without spaces
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+|(?<=[。！？])\s*")
_MAX_CHUNK_CHARS = 450
_MIN_FREE_DISK_MB = 300


@dataclass(frozen=True)
class InstalledModelInfo:
    from_code: str
    from_name: str
    to_code: str
    to_name: str
    version: str
    package_path: str


@dataclass(frozen=True)
class TranslationRoute:
    source_code: str
    target_code: str
    mode: str  # "direct" | "pivot_en"
    hops: tuple[tuple[str, str], ...]


class ArgosModelManager:
    """
    Thread-safe registry, route resolver, and reference-counted LRU model cache
    for Argos Translate CTranslate2 language packages.

    Guarantees:
    - Never triggers model downloads during application startup or translation requests.
    - Never evicts a translator model while an active translation thread holds a lease.
    - Preserves paragraph newlines, indentation, and CJK/Devanagari/Latin punctuation.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._loaded_translators: OrderedDict[tuple[str, str], object] = OrderedDict()
        self._active_refs: dict[tuple[str, str], int] = {}
        self._pair_locks: dict[tuple[str, str], threading.Lock] = {}
        self._argos_configured = False
        self._active_packages_dir: Path | None = None

    def _ensure_argos_env(self, settings: Settings | None = None) -> Path:
        cfg = settings or get_settings()
        with self._lock:
            configured_raw = cfg.ARGOS_PACKAGES_DIR.strip()
            if configured_raw:
                candidate = Path(configured_raw).expanduser()
                if not candidate.is_absolute():
                    candidate = (BACKEND_DIR / candidate).resolve()
                else:
                    candidate = candidate.resolve()
                candidate.mkdir(parents=True, exist_ok=True)
                os.environ["ARGOS_PACKAGES_DIR"] = str(candidate)
                self._active_packages_dir = candidate
                self._argos_configured = True
                return candidate

            if self._active_packages_dir is not None and self._argos_configured:
                return self._active_packages_dir

            default_data = Path.home() / ".local" / "share" / "argos-translate"
            try:
                default_data.mkdir(parents=True, exist_ok=True)
                pkg_dir = default_data / "packages"
                pkg_dir.mkdir(parents=True, exist_ok=True)
                probe = pkg_dir / ".write_probe"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink(missing_ok=True)
                self._active_packages_dir = pkg_dir
            except OSError:
                # Fallback inside workspace when ~/.local is restricted (e.g. sandbox)
                base_dir = BACKEND_DIR / ".argos_models"
                (base_dir / "data").mkdir(parents=True, exist_ok=True)
                (base_dir / "config").mkdir(parents=True, exist_ok=True)
                (base_dir / "cache").mkdir(parents=True, exist_ok=True)
                (base_dir / "packages").mkdir(parents=True, exist_ok=True)
                os.environ.setdefault("XDG_DATA_HOME", str(base_dir / "data"))
                os.environ.setdefault("XDG_CONFIG_HOME", str(base_dir / "config"))
                os.environ.setdefault("XDG_CACHE_HOME", str(base_dir / "cache"))
                os.environ.setdefault("ARGOS_PACKAGES_DIR", str(base_dir / "packages"))
                self._active_packages_dir = base_dir / "packages"

            self._argos_configured = True
            return self._active_packages_dir

    def _import_argos(self, settings: Settings | None = None):
        self._ensure_argos_env(settings)
        import argostranslate.package as argos_package
        import argostranslate.settings as argos_settings
        import argostranslate.translate as argos_translate

        if self._active_packages_dir is not None:
            argos_settings.package_data_dir = self._active_packages_dir
            if self._active_packages_dir not in argos_settings.package_dirs:
                argos_settings.package_dirs = [self._active_packages_dir]

        return argos_package, argos_translate

    @staticmethod
    def _is_valid_package_dir(pkg) -> bool:
        pkg_path = getattr(pkg, "package_path", None)
        if not pkg_path:
            return False
        path = Path(pkg_path)
        if not (path / "metadata.json").is_file():
            return False
        model_dir = path / "model"
        return model_dir.is_dir() and any(model_dir.iterdir())

    def get_installed_packages(
        self, settings: Settings | None = None
    ) -> list[InstalledModelInfo]:
        try:
            argos_package, _ = self._import_argos(settings)
            raw_packages = argos_package.get_installed_packages()
        except OSError as exc:
            logger.warning("Could not scan Argos packages directory: %s", exc)
            return []
        except Exception as exc:
            logger.warning("Unexpected error listing Argos packages: %s", exc)
            return []

        models: list[InstalledModelInfo] = []
        seen: set[tuple[str, str]] = set()
        for pkg in raw_packages:
            if getattr(pkg, "type", "translate") != "translate":
                continue
            if not self._is_valid_package_dir(pkg):
                continue
            pair = (pkg.from_code.lower(), pkg.to_code.lower())
            if pair in seen:
                continue
            seen.add(pair)
            models.append(
                InstalledModelInfo(
                    from_code=pair[0],
                    from_name=str(getattr(pkg, "from_name", pair[0])),
                    to_code=pair[1],
                    to_name=str(getattr(pkg, "to_name", pair[1])),
                    version=str(getattr(pkg, "package_version", "1.0")),
                    package_path=str(pkg.package_path),
                )
            )
        models.sort(key=lambda m: (m.from_code, m.to_code))
        return models

    def resolve_route(
        self,
        source_code: str,
        target_code: str,
        settings: Settings | None = None,
    ) -> TranslationRoute | None:
        src = (source_code or "").strip().lower()
        tgt = (target_code or "").strip().lower()
        if not src or not tgt or src == tgt:
            return None

        installed = {(m.from_code, m.to_code) for m in self.get_installed_packages(settings)}
        if (src, tgt) in installed:
            return TranslationRoute(
                source_code=src,
                target_code=tgt,
                mode="direct",
                hops=((src, tgt),),
            )

        if src != "en" and tgt != "en" and (src, "en") in installed and ("en", tgt) in installed:
            return TranslationRoute(
                source_code=src,
                target_code=tgt,
                mode="pivot_en",
                hops=((src, "en"), ("en", tgt)),
            )

        return None

    def get_supported_routes(
        self, allowed_codes: list[str], settings: Settings | None = None
    ) -> list[dict]:
        concrete = [c.lower() for c in allowed_codes if c and c.lower() != "auto"]
        routes: list[dict] = []
        installed = {(m.from_code, m.to_code) for m in self.get_installed_packages(settings)}

        for src in concrete:
            for tgt in concrete:
                if src == tgt:
                    continue
                if (src, tgt) in installed:
                    routes.append({"from_code": src, "to_code": tgt, "mode": "direct"})
                elif src != "en" and tgt != "en" and (src, "en") in installed and ("en", tgt) in installed:
                    routes.append({"from_code": src, "to_code": tgt, "mode": "pivot_en"})
        return routes

    @staticmethod
    def _dispose_translator(translator_obj: object) -> None:
        if hasattr(translator_obj, "translator"):
            try:
                delattr(translator_obj, "translator")
            except Exception:
                pass

    def clear_loaded_models(self) -> None:
        with self._lock:
            idle_pairs = [
                pair for pair in self._loaded_translators if self._active_refs.get(pair, 0) <= 0
            ]
            for pair in idle_pairs:
                obj = self._loaded_translators.pop(pair)
                self._dispose_translator(obj)
            if not self._loaded_translators:
                self._active_refs.clear()
            gc.collect()

    def _evict_idle_if_needed(self, max_loaded: int) -> None:
        evicted_any = False
        while len(self._loaded_translators) >= max_loaded:
            victim_pair = None
            for pair in self._loaded_translators:
                if self._active_refs.get(pair, 0) <= 0:
                    victim_pair = pair
                    break
            if victim_pair is None:
                # All loaded models currently have active translation leases; allow temporary overrun rather than corrupting active inference
                break
            evicted_obj = self._loaded_translators.pop(victim_pair)
            logger.info("Evicting idle Argos translator from RAM: %s", victim_pair)
            self._dispose_translator(evicted_obj)
            evicted_any = True

        if evicted_any:
            gc.collect()

    @contextmanager
    def _acquire_translator(self, from_code: str, to_code: str, settings: Settings):
        pair = (from_code, to_code)
        max_loaded = max(1, int(settings.ARGOS_MAX_LOADED_MODELS or 3))

        with self._lock:
            pair_lock = self._pair_locks.setdefault(pair, threading.Lock())

        with pair_lock:
            with self._lock:
                translator = self._loaded_translators.get(pair)
                if translator is not None:
                    self._loaded_translators.move_to_end(pair)
                    self._active_refs[pair] = self._active_refs.get(pair, 0) + 1
                else:
                    translator = None

            if translator is None:
                argos_package, argos_translate = self._import_argos(settings)
                matching_pkg = None
                for pkg in argos_package.get_installed_packages():
                    if (
                        getattr(pkg, "type", "translate") == "translate"
                        and pkg.from_code.lower() == from_code
                        and pkg.to_code.lower() == to_code
                        and self._is_valid_package_dir(pkg)
                    ):
                        matching_pkg = pkg
                        break

                if matching_pkg is None:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=(
                            f"Argos translation model '{from_code} -> {to_code}' is not installed. "
                            f"Install it with: python scripts/install_argos_models.py --pairs {from_code}-{to_code}"
                        ),
                    )

                from_lang = argos_translate.Language(from_code, matching_pkg.from_name)
                to_lang = argos_translate.Language(to_code, matching_pkg.to_name)
                new_translator = argos_translate.PackageTranslation(
                    from_lang, to_lang, matching_pkg
                )

                with self._lock:
                    existing = self._loaded_translators.get(pair)
                    if existing is not None:
                        translator = existing
                        self._loaded_translators.move_to_end(pair)
                    else:
                        self._evict_idle_if_needed(max_loaded)
                        self._loaded_translators[pair] = new_translator
                        translator = new_translator
                    self._active_refs[pair] = self._active_refs.get(pair, 0) + 1

            try:
                yield translator
            finally:
                with self._lock:
                    remaining = max(0, self._active_refs.get(pair, 1) - 1)
                    if remaining == 0:
                        self._active_refs.pop(pair, None)
                    else:
                        self._active_refs[pair] = remaining
                    # Enforce cache bound cleanly if a burst temporarily exceeded max_loaded
                    if len(self._loaded_translators) > max_loaded:
                        self._evict_idle_if_needed(max_loaded + 1)

    @staticmethod
    def _split_long_paragraph(paragraph: str) -> list[str]:
        if len(paragraph) <= _MAX_CHUNK_CHARS:
            return [paragraph]

        sentences = _SENTENCE_SPLIT_RE.split(paragraph)
        chunks: list[str] = []
        current = ""
        for sent in sentences:
            part = sent.strip()
            if not part:
                continue
            if len(current) + len(part) + 1 <= _MAX_CHUNK_CHARS:
                current = f"{current} {part}".strip()
                continue

            if current:
                chunks.append(current)
                current = ""

            if len(part) <= _MAX_CHUNK_CHARS:
                current = part
                continue

            # Wrap overly long single sentences on word boundaries, or fixed char slices for unspaced CJK text
            words = part.split()
            if len(words) == 1 and len(words[0]) > _MAX_CHUNK_CHARS:
                token = words[0]
                for idx in range(0, len(token), _MAX_CHUNK_CHARS):
                    slice_txt = token[idx : idx + _MAX_CHUNK_CHARS]
                    if idx + _MAX_CHUNK_CHARS < len(token):
                        chunks.append(slice_txt)
                    else:
                        current = slice_txt
            else:
                buf = ""
                for word in words:
                    if len(word) > _MAX_CHUNK_CHARS:
                        if buf:
                            chunks.append(buf)
                            buf = ""
                        for idx in range(0, len(word), _MAX_CHUNK_CHARS):
                            chunks.append(word[idx : idx + _MAX_CHUNK_CHARS])
                    elif len(buf) + len(word) + 1 <= _MAX_CHUNK_CHARS:
                        buf = f"{buf} {word}".strip()
                    else:
                        if buf:
                            chunks.append(buf)
                        buf = word
                current = buf

        if current:
            chunks.append(current)
        return chunks

    def translate_sync(
        self,
        *,
        text: str,
        source_code: str,
        target_code: str,
        settings: Settings | None = None,
    ) -> tuple[str, TranslationRoute]:
        cfg = settings or get_settings()
        route = self.resolve_route(source_code, target_code, cfg)
        if route is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    f"No installed Argos model supports '{source_code} -> {target_code}' "
                    "(direct or English pivot). Run backend/scripts/install_argos_models.py to install required models."
                ),
            )

        lines = text.splitlines()
        if not lines:
            return text, route

        translated_lines: list[str] = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                translated_lines.append("")
                continue

            leading_ws = line[: len(line) - len(line.lstrip())]
            trailing_ws = line[len(line.rstrip()) :]
            chunks = self._split_long_paragraph(stripped)

            out_chunks: list[str] = []
            for chunk in chunks:
                current_text = chunk
                for hop_from, hop_to in route.hops:
                    with self._acquire_translator(hop_from, hop_to, cfg) as translator:
                        try:
                            current_text = (translator.translate(current_text) or "").strip()
                        except Exception as exc:
                            logger.exception("Argos CTranslate2 execution error for %s->%s", hop_from, hop_to)
                            raise HTTPException(
                                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                                detail=f"Translation engine failed for '{hop_from} -> {hop_to}'.",
                            ) from exc
                out_chunks.append(current_text)

            joined = " ".join(part for part in out_chunks if part)
            translated_lines.append(f"{leading_ws}{joined}{trailing_ws}")

        return "\n".join(translated_lines), route

    def install_pairs(
        self,
        pairs: list[tuple[str, str]],
        *,
        settings: Settings | None = None,
    ) -> dict[str, list[str]]:
        cfg = settings or get_settings()
        pkg_dir = self._ensure_argos_env(cfg)
        usage = shutil.disk_usage(pkg_dir)
        free_mb = usage.free / (1024 * 1024)
        if free_mb < _MIN_FREE_DISK_MB:
            raise RuntimeError(
                f"Insufficient disk space in {pkg_dir}: {free_mb:.1f} MB free (need >= {_MIN_FREE_DISK_MB} MB)."
            )

        argos_package, argos_translate = self._import_argos(cfg)
        already = {(m.from_code, m.to_code) for m in self.get_installed_packages(cfg)}

        report: dict[str, list[str]] = {
            "installed": [],
            "skipped_already_installed": [],
            "unavailable": [],
            "failed": [],
        }

        to_fetch = []
        seen_fetch: set[tuple[str, str]] = set()
        for src, tgt in pairs:
            norm = (src.strip().lower(), tgt.strip().lower())
            if not norm[0] or not norm[1] or norm[0] == norm[1] or norm in seen_fetch:
                continue
            seen_fetch.add(norm)
            if norm in already:
                report["skipped_already_installed"].append(f"{norm[0]}->{norm[1]}")
            else:
                to_fetch.append(norm)

        if not to_fetch:
            return report

        logger.info("Updating Argos package index...")
        try:
            argos_package.update_package_index()
        except Exception as exc:
            raise RuntimeError(f"Could not download Argos package index: {exc}") from exc

        available = {
            (p.from_code.lower(), p.to_code.lower()): p
            for p in argos_package.get_available_packages()
        }

        for pair in to_fetch:
            label = f"{pair[0]}->{pair[1]}"
            pkg = available.get(pair)
            if pkg is None:
                report["unavailable"].append(label)
                continue

            download_path: Path | None = None
            try:
                logger.info("Downloading Argos package %s (v%s)...", label, pkg.package_version)
                download_path = Path(pkg.download())
                if not zipfile.is_zipfile(download_path):
                    raise ValueError(f"Downloaded file {download_path} is not a valid archive.")
                with zipfile.ZipFile(download_path, "r") as zf:
                    bad = zf.testzip()
                    if bad is not None:
                        raise ValueError(f"Corrupt entry inside model archive: {bad}")

                argos_package.install_from_path(str(download_path))
                argos_translate.get_installed_languages.cache_clear()
                installed_now = {(m.from_code, m.to_code) for m in self.get_installed_packages(cfg)}
                if pair not in installed_now:
                    raise RuntimeError(f"Verification after install failed for {label}")

                report["installed"].append(label)
                logger.info("Installed and verified Argos package %s.", label)
            except Exception as exc:
                logger.error("Failed installing Argos package %s: %s", label, exc)
                report["failed"].append(f"{label}: {exc}")
            finally:
                if download_path and download_path.exists():
                    try:
                        download_path.unlink()
                    except OSError:
                        pass

        return report

    def diagnostics(self, allowed_codes: list[str], settings: Settings | None = None) -> dict:
        cfg = settings or get_settings()
        installed = self.get_installed_packages(cfg)
        routes = self.get_supported_routes(allowed_codes, cfg)
        pkg_dir = self._ensure_argos_env(cfg)
        with self._lock:
            loaded_count = len(self._loaded_translators)
            active_leases = sum(self._active_refs.values())
        return {
            "packages_dir": str(pkg_dir),
            "installed_count": len(installed),
            "installed_packages": [
                {
                    "pair": f"{m.from_code}->{m.to_code}",
                    "from_code": m.from_code,
                    "to_code": m.to_code,
                    "from_name": m.from_name,
                    "to_name": m.to_name,
                    "version": m.version,
                }
                for m in installed
            ],
            "available_routes_count": len(routes),
            "available_routes": routes,
            "loaded_in_memory_count": loaded_count,
            "active_translation_leases": active_leases,
            "max_loaded_models": max(1, int(cfg.ARGOS_MAX_LOADED_MODELS or 3)),
        }


model_manager = ArgosModelManager()

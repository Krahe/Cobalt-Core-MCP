"""Verify or locally install the pinned Windows Nickel loader. Never execute it."""
import hashlib
import io
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from zipfile import BadZipFile, ZipFile


class NickelError(RuntimeError):
    """A problem the player can fix without modifying the game installation."""


ZIP_NAME = "Nickel-1.21.3-Windows.zip"
URL = f"https://github.com/Shockah/Nickel/releases/download/release/1.21.3/{ZIP_NAME}"
ZIP_SHA256 = "2f9e69fa2e26293e76e2d5c1feab0af698f3f09a7ac1ac248e8836dfcefde8cf"
_ZIP_BYTES = 38_078_854

# SHA-256 over all 312 non-directory ZIP members in casefolded path order.
# Records use the exact format in _verify_tree, relative to the Nickel folder.
_TREE_SHA256 = "1b45d0fb94c787cbffc12e91858a5fa9cc1df484aafaa9787c0f24c4a161bc6a"
_EXES = {
    "nickel.exe": "ba3aecbeb478a5e436a85b7fa6f75e254d9435f65aedba5361622b2585416f5c",
    "nickellauncher.exe": "20218a683d149a8c66478ee96f38fd7435973349075d2392bac6dabcb458b176",
}
_LOCALES = "cs de es fr it ja ko pl pt-BR ru tr zh-Hans zh-Hant".split()
_RECOVERY = (
    "Your Nickel folder was left in place. Move it somewhere safe, then run setup "
    f"again with the complete {ZIP_NAME} beside the setup script."
)
_GET_ZIP = f"Save {URL} beside the setup script, keeping the ZIP intact."


def _present(path: Path) -> bool:
    # Count broken symlinks as occupied and surface access errors.
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _reject_link(path: Path) -> None:
    if path.is_symlink() or path.is_junction():
        raise NickelError(f"Expected an ordinary file or folder at {path}, found a link. {_RECOVERY}")


def _stock_files(folder: Path):
    # Include all bundled binaries, debug files, metadata and built-in mods.
    # Do not walk user mods (ModLibrary), saves, settings, or log directories.
    for path in folder.iterdir():
        if path.name.casefold().endswith((".exe", ".dll", ".xml", ".pdb", ".deps.json", ".runtimeconfig.json")):
            _reject_link(path)
            yield path
    for locale in _LOCALES:
        _reject_link(folder / locale)
        path = folder / locale / "System.CommandLine.resources.dll"
        _reject_link(path)
        yield path
    pending = [folder / "InternalModLibrary"]
    while pending:
        path = pending.pop()
        _reject_link(path)
        if path.is_dir():
            pending.extend(path.iterdir())
        else:
            yield path


def _verify_tree(folder: Path) -> None:
    _reject_link(folder)
    if not folder.is_dir():
        raise NickelError(f"Expected a Nickel folder at {folder}. {_RECOVERY}")
    if not (folder / "Nickel.exe").is_file() and (folder / "Nickel" / "Nickel.exe").is_file():
        raise NickelError(
            r"One folder too deep. Rename the outer folder to Nickel-backup first. "
            r"Then move the inner Nickel folder beside Setup.cmd "
            r"so the path ends in Nickel\Nickel.exe instead of Nickel\Nickel\Nickel.exe."
        )
    mods = folder / "ModLibrary"
    _reject_link(mods)
    if _present(mods) and not mods.is_dir():
        raise NickelError(f"Expected a folder at {mods}. {_RECOVERY}")
    for name in ("Nickel.exe", "NickelLauncher.exe", "Nickel.dll", "NickelLauncher.dll",
                 "Nickel.runtimeconfig.json", "NickelLauncher.runtimeconfig.json", "coreclr.dll"):
        if not (folder / name).is_file():
            raise NickelError(f"Incomplete Nickel folder. Missing {name}. {_RECOVERY}")

    tree = hashlib.sha256()
    for path in sorted(_stock_files(folder), key=lambda p: p.relative_to(folder).as_posix().casefold()):
        if not path.is_file():
            raise NickelError(f"Incomplete Nickel folder. Missing {path}. {_RECOVERY}")
        name = path.relative_to(folder).as_posix().casefold()
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if name in _EXES and digest != _EXES[name]:
            raise NickelError(f"{path.name} does not match Windows Nickel 1.21.3. {_RECOVERY}")
        tree.update(f"{name}\0{path.stat().st_size}\0{digest}\n".encode())
    if tree.hexdigest() != _TREE_SHA256:
        raise NickelError(
            "Nickel is incomplete or differs from Windows Nickel 1.21.3. "
            f"Keep extra mods in ModLibrary. {_RECOVERY}"
        )


def _missing(root: Path) -> NickelError:
    outer = root / Path(ZIP_NAME).stem
    if (outer / "Nickel" / "Nickel.exe").is_file():
        return NickelError(
            f"One folder too deep. Move the Nickel folder inside {outer.name} beside the setup script."
        )
    return NickelError(
        f"Windows Nickel 1.21.3 is missing. {_GET_ZIP} Or run setup with --nickel-zip "
        "and the path to that ZIP, or --download-nickel to let setup fetch it."
    )


def verify_nickel(root: Path) -> None:
    """Check the installed loader without making changes or contacting GitHub."""
    try:
        if not _present(root / "Nickel"):
            raise _missing(root)
        _verify_tree(root / "Nickel")
    except OSError as exc:
        raise NickelError(f"Could not read the Nickel installation. {exc}") from exc


class _GitHubRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.netloc.lower() not in {
            "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
        }:
            raise NickelError(f"Unexpected download redirect. {_GET_ZIP}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download() -> bytes:
    try:
        with build_opener(_GitHubRedirects()).open(URL, timeout=30) as response:
            return response.read(_ZIP_BYTES + 1)
    except (OSError, HTTPException, ValueError) as exc:
        raise NickelError(f"Could not download Nickel. {exc}. {_GET_ZIP}") from exc


def ensure_nickel(root: Path, *, archive: Path | None = None, download: bool = False,
                  check_only: bool = False) -> str:
    """Use a verified existing tree or ZIP. A check never downloads or extracts."""
    if archive is not None and download:
        raise NickelError("Choose either --nickel-zip or --download-nickel.")
    destination = root / "Nickel"
    source = archive if archive is not None else root / ZIP_NAME
    try:
        if _present(destination):
            verify_nickel(root)
            return "Verified the existing Windows Nickel 1.21.3 installation."
        if archive is not None or ((not download or check_only) and _present(source)):
            if not source.is_file():
                raise NickelError(f"Nickel ZIP file not found at {source}. {_GET_ZIP}")
            with source.open("rb") as stream:
                data = stream.read(_ZIP_BYTES + 1)
        elif download and not check_only:
            data = _download()
        else:
            raise _missing(root)

        # Pin the exact bytes passed to ZipFile, even if the source is replaced.
        if len(data) != _ZIP_BYTES or hashlib.sha256(data).hexdigest() != ZIP_SHA256:
            raise NickelError(
                f"Wrong version or damaged Nickel ZIP. Expected {ZIP_NAME} "
                f"({_ZIP_BYTES:,} bytes, SHA-256 {ZIP_SHA256}). "
                f"Move any damaged ZIP aside first. {_GET_ZIP}"
            )
        if check_only:
            return "Verified the Windows Nickel 1.21.3 ZIP. Setup can install it locally."

        # Same volume, private staging, and one non-overwriting rename on Windows.
        with TemporaryDirectory(prefix=".nickel-", dir=root) as temporary:
            stage = Path(temporary)
            with ZipFile(io.BytesIO(data)) as bundle:
                bundle.extractall(stage)
            verify_nickel(stage)
            if _present(destination):
                raise NickelError("A Nickel folder appeared during setup. It was preserved. Run setup again.")
            (stage / "Nickel").rename(destination)
        return "Installed and verified Windows Nickel 1.21.3 beside the setup script."
    except (OSError, BadZipFile) as exc:
        raise NickelError(f"Could not read or install Nickel in {root}. {exc}") from exc

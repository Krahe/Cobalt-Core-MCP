"""Private Windows settings and a dedicated exchange directory.

Keep keys on the local disk. Use a new random nonce for each AES-GCM message,
with the protocol revision and receiver's expected filename as associated data.
"""
import base64
import ctypes
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MARKER = 'GameRelay.link'
MAGIC = b'game-relay/v1/'
LOCAL = Path(__file__).resolve().parents[1]
STATE = LOCAL / 'private'
SHARE_NAME = 'GameRelayShare'
MESSAGE_LIMIT = 32 * 1024 * 1024
REQUEST_LIMIT = 64 * 1024
UNCERTAIN = ("The game link was interrupted. An action might have landed. "
             "Check the game before reconnecting and do not repeat the action.")


class LinkError(Exception):
    """Safe to show to a tester. No raw exceptions, paths or keys."""


def encode(v):
    return json.dumps(v, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate JSON key')
    return result


def _number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError('Not finite')
    return value


def decode(raw):
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_object,
                          parse_float=_number, parse_constant=_number)
        if not isinstance(data, dict):
            raise ValueError('Expected object')
        encode(data)  # Reject escaped lone surrogates too.
        return data
    except (UnicodeError, ValueError, RecursionError, OverflowError):
        raise LinkError('Invalid or duplicate JSON fields.') from None


def check_path(p, *, folder=False):
    info = p.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or
            (not stat.S_ISDIR(info.st_mode) if folder else
             (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))):
        raise LinkError('Use regular files and folders. Links and redirected paths are unsupported.')


def read_bounded(path, limit):
    check_path(path)
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise LinkError('A relay file exceeds its size limit.')
    return data


def atomic(path, data, replace=False):
    """Publish in one operation. Never replace an existing command or receipt."""
    temp = path.with_name('.tmp-' + secrets.token_hex(16))
    with temp.open('xb') as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if replace:
            os.replace(temp, path)
        elif os.name == 'nt':
            temp.rename(path)
        else:
            os.link(temp, path)
            temp.unlink()
    finally:
        temp.unlink(missing_ok=True)


def code(key):
    raw = base64.b32encode(key).decode().rstrip('=')
    return '-'.join(raw[i:i+5] for i in range(0,len(raw),5))


def parse_code(user):
    text = re.sub(r'[\s-]', '', user.upper())
    if not re.fullmatch('[A-Z2-7]{26}', text):
        raise LinkError('Enter the whole pairing code shown by Host Setup.')
    key = base64.b32decode(text + '======')
    if code(key).replace('-', '') != text:
        raise LinkError('Pairing code transcription error.')
    return key


def protect(data, *, opening=False):
    # Current user and machine, never the machine-wide DPAPI option.
    if os.name != 'nt':
        raise LinkError('Pairing requires a Windows desktop.')
    class Blob(ctypes.Structure):
        _fields_ = [('size', ctypes.c_uint32), ('ptr', ctypes.c_void_p)]
    raw = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(raw))
    dest = Blob()
    api = ctypes.windll.crypt32
    fn = api.CryptUnprotectData if opening else api.CryptProtectData
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(dest)):
        raise LinkError('Windows could not open the local pairing. Use the original account or pair again.')
    try:
        return ctypes.string_at(dest.ptr, dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.ptr))


class Box:
    def __init__(self, directory, key):
        self.directory = directory
        check_path(directory, folder=True)
        if len(key) != 16:
            raise LinkError('Check the pairing code.')
        self._cipher = AESGCM(key)

    def _path(self, name):
        if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9.-]{0,111}', name):
            raise LinkError('Invalid relay file label.')
        return self.directory / name

    def write(self, name, value, *, replace=False, limit=MESSAGE_LIMIT):
        raw = encode(value)
        if len(raw) > limit:
            raise LinkError('Message too large. Use a smaller image or fewer results.')
        nonce = secrets.token_bytes(12)
        payload = nonce + self._cipher.encrypt(nonce, raw, MAGIC + name.encode('ascii'))
        atomic(self._path(name), payload, replace)

    def read(self, name, limit=MESSAGE_LIMIT):
        data = read_bounded(self._path(name),limit+28)
        if len(data)<28:
            raise LinkError('Incomplete relay message. Reconnect both sides.')
        try:
            plain = self._cipher.decrypt(data[:12], data[12:], MAGIC + name.encode('ascii'))
        except InvalidTag:
            raise LinkError('The link could not be verified. Check the shared folder and pairing code.') from None
        return decode(plain)

    def require_marker(self):
        try:
            if self.read(MARKER, 256) != {'format':1,'kit':'Game Relay'}:
                raise LinkError('Incorrect pairing.')
        except FileNotFoundError:
            raise LinkError('No GameRelay.link here. Share only the folder made by Host Setup.') from None

    def clear(self, name):
        try:
            path = self._path(name)
            check_path(path)
            path.unlink()
        except FileNotFoundError:
            pass


def local_drive(p):
    return (p.is_absolute() and (os.name != "nt" or (
        re.fullmatch(r'[a-zA-Z]:',p.drive) and
        ctypes.windll.kernel32.GetDriveTypeW(p.anchor) in (2,3))))


def checked_directory(folder, *, host=False):
    p = Path(folder).expanduser()
    if not p.is_absolute() or '..' in p.parts or (host and not local_drive(p)):
        raise LinkError('Choose an absolute path. The host folder must be on a local disk.')
    for parent in [*reversed(p.parents),p]:
        if parent == Path(p.anchor):
            continue
        check_path(parent, folder=True)
    p = p.resolve(strict=True)
    if (host and (not local_drive(p) or p == Path(p.anchor))) or p == Path.home() or p.is_relative_to(LOCAL) or LOCAL.is_relative_to(p):
        raise LinkError('Use a separate exchange folder outside the application.')
    return p


def private_dir():
    STATE.mkdir(exist_ok=True)
    check_path(STATE,folder=True)
    return STATE


def save_config(role, folder, key, **extra):
    raw = encode(dict(share=str(folder), key=key.hex(), role=role, **extra))
    atomic(private_dir()/(role+'.dat'), protect(raw), replace=True)


def load_config(role):
    try:
        item = decode(protect(read_bounded(private_dir()/(role+'.dat'),32768),opening=True))
        if item['role']!=role:
            raise ValueError
        key=bytes.fromhex(item['key'])
        directory=checked_directory(item['share'],host=role=='host')
        box=Box(directory,key)
        box.require_marker()
        return item,box
    except FileNotFoundError:
        raise LinkError('Check VMware sharing. If the host pairing folder is gone, use a fresh host extraction and pair the VM again.') from None
    except (KeyError,TypeError,ValueError,OSError):
        raise LinkError('Cannot read the local setup or shared folder. Check access and pair again.') from None

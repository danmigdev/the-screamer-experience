"""Bounded, no-clobber extraction of untrusted Screamer 1995 DAT archives.

Only flat DOS-style member names are supported. Output directories must not exist;
validated output is published with an atomic no-replace rename. Incomplete private
staging directories are retained for diagnosis, never merged into an existing tree.
"""
import ctypes
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import tempfile

import lzw


@dataclass(frozen=True)
class Limits:
    archive_bytes: int = 128 * 1024 * 1024
    member_bytes: int = 64 * 1024 * 1024
    total_bytes: int = 512 * 1024 * 1024
    members: int = 8192


DEFAULT_LIMITS = Limits()


@dataclass(frozen=True)
class Member:
    name: str
    offset: int
    packed: int
    size: int
    flags: int


def checked_path(value):
    path = Path(os.path.abspath(value))
    for component in reversed((path, *path.parents)):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Reparse/symlink paths are not supported: '+str(component))
    return path.resolve(strict=False)


def member_name(name):
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,14}', name):
        raise ValueError('Unsafe or unsupported archive member name: '+repr(name))
    if name.endswith('.'):
        raise ValueError('Trailing dot in archive member name')
    base = name.split('.')[0].casefold()
    if base in {'con', 'prn', 'aux', 'nul', 'conin$', 'conout$'} or re.fullmatch(r'(?:com|lpt)[0-9]', base):
        raise ValueError('Reserved device name in archive')
    return name


def inspect(data, limits=DEFAULT_LIMITS):
    for value in (limits.archive_bytes, limits.member_bytes, limits.total_bytes, limits.members):
        if type(value) is not int or value <= 0:
            raise ValueError('Extraction limits must be positive integers')
    if not 4 <= len(data) <= limits.archive_bytes:
        raise ValueError('Archive is truncated or exceeds its size limit')
    directory_size, = struct.unpack_from('<I', data, len(data)-4)
    start = len(data)-4-directory_size
    if start < 0 or directory_size == 0 or directory_size % 32 or directory_size // 32 > limits.members+1:
        raise ValueError('Invalid or oversized DAT directory')
    members, names, total, ended = [], set(), 0, False
    for pos in range(start, len(data)-4, 32):
        encoded = data[pos:pos+16]
        decoded = bytes(b ^ 0x3A for b in encoded)
        if b'\0' not in decoded:
            raise ValueError('Unterminated archive member name')
        raw_name = decoded.split(b'\0', 1)[0]
        if not raw_name:
            ended = True
            continue
        if ended:
            raise ValueError('Nonempty directory entry after terminator')
        try:
            name = member_name(raw_name.decode('ascii'))
        except UnicodeDecodeError as error:
            raise ValueError('Non-ASCII archive member name') from error
        if name.casefold() in names:
            raise ValueError('Duplicate/case-aliased archive member: '+name)
        names.add(name.casefold())
        offset, packed, size, flags = struct.unpack_from('<4I', data, pos+16)
        if flags & ~3:
            raise ValueError('Unsupported member flags: '+name)
        if not 0 < packed <= limits.archive_bytes or not 0 < size <= limits.member_bytes:
            raise ValueError('Empty or oversized member: '+name)
        if offset > start or packed > start-offset:
            raise ValueError('Member overlaps directory or lies outside archive: '+name)
        if not flags & 2 and packed != size:
            raise ValueError('Uncompressed member length mismatch: '+name)
        total += size
        if total > limits.total_bytes:
            raise ValueError('Total decoded size exceeds extraction limit')
        members.append(Member(name, offset, packed, size, flags))
        if len(members) > limits.members:
            raise ValueError('Too many archive members')
    if not members:
        raise ValueError('Archive contains no nonempty members')
    ranges = sorted((m.offset, m.offset+m.packed) for m in members)
    if any(right[0] < left[1] for left, right in zip(ranges, ranges[1:])):
        raise ValueError('Overlapping archive member ranges')
    return members


def read_archive(source, expected_sha256=None, limits=DEFAULT_LIMITS):
    source = checked_path(source)
    if not source.is_file() or source.stat().st_size > limits.archive_bytes:
        raise ValueError('Missing or oversized archive')
    with source.open('rb') as stream:
        data = stream.read(limits.archive_bytes+1)
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError('Archive does not match the selected supported input identity')
    return data, inspect(data, limits), digest


def publish_directory(staging, target):
    staging, target = checked_path(staging), checked_path(target)
    if target.exists():
        raise FileExistsError('Refusing to replace existing output: '+str(target))
    if os.name == 'nt':
        # Windows rename fails even for an existing empty destination directory.
        os.rename(staging, target)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, 'renameat2', None)
    if rename is None:
        raise OSError('Atomic no-replace directory publication is unavailable on this platform')
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(staging), -100, os.fsencode(target), 1):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))


class Transaction:
    def __init__(self, target, label):
        self.target = checked_path(target)
        self.parent = checked_path(self.target.parent)
        if not self.parent.is_dir() or self.target.exists():
            raise FileExistsError('Output must be new, with an existing parent directory: '+str(self.target))
        self.label = label
        self.lock_path = self.parent/('.'+self.target.name+'.lock')
        self.lock = None
        self.staging = None
        self.committed = False

    def __enter__(self):
        self.lock = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.write(self.lock, b'TSE local output transaction\n')
            if self.target.exists():
                raise FileExistsError('Output appeared before staging')
            self.staging = Path(tempfile.mkdtemp(prefix='.'+self.target.name+'.'+self.label+'-', dir=self.parent))
            return self
        except BaseException:
            os.close(self.lock)
            self.lock = None
            self.lock_path.unlink()
            raise

    def commit(self, directory=None):
        publish_directory(directory or self.staging, self.target)
        self.committed = True

    def __exit__(self, exc_type, error, traceback):
        if error is not None and self.staging and self.staging.is_dir():
            try:
                with (self.staging/'.failure.json').open('x', encoding='utf-8') as stream:
                    json.dump({'status': 'failed', 'error': str(error), 'published': self.committed}, stream, indent=2)
                    stream.write('\n')
            except OSError:
                pass
        if self.lock is not None:
            owned = os.fstat(self.lock)
            os.close(self.lock)
            try:
                current = self.lock_path.lstat()
                if current.st_ino == owned.st_ino and current.st_dev == owned.st_dev:
                    self.lock_path.unlink()
            except OSError:
                pass
        return False


def unpack(data, member):
    raw = data[member.offset:member.offset+member.packed]
    try:
        result = lzw.decode(raw, member.size, strict_limit=True) if member.flags & 2 else raw
    except lzw.LzwError as error:
        raise ValueError('Invalid compressed member '+member.name+': '+str(error)) from error
    if len(result) != member.size:
        raise ValueError('Decoded length mismatch: '+member.name)
    return result


def extract(source, target, *, expected_sha256=None, limits=DEFAULT_LIMITS, raw=False):
    data, members, digest = read_archive(source, expected_sha256, limits)
    report = {'archive_sha256': digest, 'archive_size': len(data), 'raw': raw, 'members': []}
    with Transaction(target, 'extract') as transaction:
        for member in members:
            value = data[member.offset:member.offset+member.packed] if raw else unpack(data, member)
            name = member.name + ('.raw' if raw else '')
            path = transaction.staging/name
            with path.open('xb') as stream:
                stream.write(value)
                stream.flush()
                os.fsync(stream.fileno())
            report['members'].append({'path': name, 'size': len(value), 'sha256': hashlib.sha256(value).hexdigest()})
        transaction.commit()
    return report


def extract_all(source, target, *, limits=DEFAULT_LIMITS):
    source, target = checked_path(source), checked_path(target)
    if not source.is_dir() or target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError('Extraction source/output trees must be separate')
    archives, names = [], set()
    total_bytes = total_members = 0
    for parent, directories, files in os.walk(source, followlinks=False):
        for name in directories:
            checked_path(Path(parent)/name)
        for name in files:
            if Path(name).suffix.casefold() != '.dat':
                continue
            path = checked_path(Path(parent)/name)
            output_name = member_name(path.stem.upper())
            if output_name.casefold() in names:
                raise ValueError('Archive basenames collide: '+output_name)
            names.add(output_name.casefold())
            _, members, identity = read_archive(path, limits=limits)
            total_bytes += sum(m.size for m in members)
            total_members += len(members)
            if len(archives) >= 64 or total_bytes > limits.total_bytes or total_members > limits.members:
                raise ValueError('Archive set exceeds aggregate extraction limits')
            archives.append((output_name, path, identity))
    if not archives:
        raise ValueError('No supported DAT archives found')
    reports = {}
    with Transaction(target, 'extract-set') as transaction:
        for name, path, identity in sorted(archives):
            reports[name] = extract(path, transaction.staging/name, expected_sha256=identity, limits=limits)
        transaction.commit()
    return reports

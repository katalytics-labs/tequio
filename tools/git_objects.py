"""Bounded invocation-local Git object stream; no policy or acceptance cache."""
import hashlib
import os
import re
import selectors
import signal
import subprocess
import time


class ObjectReadError(ValueError):
    pass


class BatchObjects:
    def __init__(self, root, *, max_object_bytes=67108864, max_bytes=536870912,
                 max_objects=100000, timeout=120, progress=None):
        self.root = root
        self.max_object_bytes, self.max_bytes = max_object_bytes, max_bytes
        self.max_objects, self.timeout, self.progress = max_objects, timeout, progress
        self.objects = self.bytes = 0
        self.started = time.monotonic()
        self.deadline = self.started + timeout
        self.last_report = 0
        self.buffer = bytearray()
        self.proc = None
        self.selector = None

    def __enter__(self):
        self.proc = subprocess.Popen(['git', '-C', str(self.root), 'cat-file', '--batch'],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, start_new_session=True,
                                     env=os.environ | {'GIT_OPTIONAL_LOCKS': '0'})
        try:
            os.set_blocking(self.proc.stdout.fileno(), False)
            self.selector = selectors.DefaultSelector()
            self.selector.register(self.proc.stdout, selectors.EVENT_READ)
        except BaseException as error:
            self.__exit__(type(error), error, error.__traceback__)
            raise
        return self

    def report(self, force=False):
        now = time.monotonic()
        if self.progress and (force or now - self.last_report >= .25):
            self.last_report = now
            self.progress({'objects_read': self.objects, 'bytes_read': self.bytes,
                           'elapsed_seconds': round(now-self.started, 3)})

    def _fill(self):
        while True:
            self.report()
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise ObjectReadError('Object read incomplete: time limit; inspect limits and retry explicitly.')
            if self.selector.select(min(.2, remaining)):
                chunk = os.read(self.proc.stdout.fileno(), 65536)
                if not chunk:
                    raise ObjectReadError('Object read incomplete: truncated Git output.')
                self.buffer.extend(chunk)
                return

    def _exact(self, size):
        while len(self.buffer) < size:
            self._fill()
        data = bytes(self.buffer[:size])
        del self.buffer[:size]
        return data

    def chunks(self, oid, kind='blob'):
        if not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', oid):
            raise ObjectReadError('Exact Git object identity required.')
        if self.objects >= self.max_objects:
            raise ObjectReadError('Object read incomplete: object count limit; inspect limits and retry explicitly.')
        try:
            self.proc.stdin.write(oid.encode()+b'\n')
            self.proc.stdin.flush()
        except OSError as exc:
            raise ObjectReadError('Git object request failed; verification incomplete.') from exc
        while b'\n' not in self.buffer:
            if len(self.buffer) > 256:
                raise ObjectReadError('Invalid Git object header.')
            self._fill()
        header, _, rest = self.buffer.partition(b'\n')
        self.buffer = bytearray(rest)
        parts = header.split()
        if len(header) > 256 or len(parts) != 3 or parts[:2] != [oid.encode(), kind.encode()] or not parts[2].isdigit():
            raise ObjectReadError('Missing or invalid Git object.')
        size = int(parts[2])
        if size > self.max_object_bytes or self.bytes + size > self.max_bytes:
            raise ObjectReadError('Object read incomplete: byte limit; inspect limits and retry explicitly.')
        self.objects += 1
        left = size
        while left:
            part = self._exact(min(65536, left))
            left -= len(part)
            self.bytes += len(part)
            self.report()
            yield part
        if self._exact(1) != b'\n':
            raise ObjectReadError('Invalid Git object terminator.')
        self.report()

    def read(self, oid, kind='blob'):
        return b''.join(self.chunks(oid, kind))

    def sha256(self, oid):
        digest = hashlib.sha256()
        for chunk in self.chunks(oid):
            digest.update(chunk)
        return digest.hexdigest()

    def __exit__(self, exc_type, exc, traceback):
        try:
            if self.proc is not None and exc_type is None:
                if self.buffer:
                    raise ObjectReadError('Unexpected trailing Git output; verification incomplete.')
                try:
                    self.proc.stdin.close()
                except BrokenPipeError:
                    pass
                end = min(self.deadline, time.monotonic()+5)
                while True:
                    self.report()
                    remaining = end-time.monotonic()
                    if remaining <= 0:
                        raise ObjectReadError('Git shutdown incomplete; inspect owned process before retry.')
                    if self.selector.select(min(.2, remaining)):
                        if os.read(self.proc.stdout.fileno(), 65536):
                            raise ObjectReadError('Unexpected trailing Git output; verification incomplete.')
                        break
                try:
                    code = self.proc.wait(timeout=max(.001,end-time.monotonic()))
                except subprocess.TimeoutExpired as error:
                    raise ObjectReadError('Git shutdown incomplete; inspect owned process before retry.') from error
                if code != 0:
                    raise ObjectReadError('Git object process failed; verification incomplete.')
        finally:
            try:
                if self.proc is not None:
                    self.proc.poll()
                    try:
                        os.killpg(self.proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    self.proc.wait(timeout=5)
            finally:
                if self.proc is not None:
                    try:
                        self.proc.stdin.close()
                    except BrokenPipeError:
                        pass
                    finally:
                        self.proc.stdout.close()
                if self.selector is not None:
                    self.selector.close()

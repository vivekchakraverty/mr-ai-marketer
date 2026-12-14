"""Putting files on an HTML website: FTP, FTPS, SFTP, or a GitHub repository.

Each transport reads and writes paths relative to the site's web root and nothing else.
`commit` exists for GitHub, where one post should be one commit (and so one deploy) however
many images it carries. For the others a write has already happened and commit does nothing.
"""
from __future__ import annotations

import base64
import ftplib
import hashlib
import io
import posixpath
import socket
import ssl
import stat
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from .errors import PublishError

_TIMEOUT = 30
GITHUB_API = "https://api.github.com"


@dataclass(frozen=True)
class Entry:
    name: str
    is_folder: bool
    size: int | None = None
    modified: str | None = None


class Transport:
    #: True when a written file only appears on the site after somebody else's build runs.
    deploys_later = False

    def read(self, path: str) -> bytes | None:
        raise NotImplementedError

    def write(self, path: str, data: bytes) -> None:
        raise NotImplementedError

    def list(self, path: str) -> list[Entry] | None:
        """What is directly inside a folder ("" is the web root). None when there is no such folder."""
        raise NotImplementedError

    def delete(self, path: str) -> None:
        """Remove one file that is known to exist."""
        raise NotImplementedError

    def commit(self, message: str) -> None:
        pass

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


# --- FTP and FTPS -----------------------------------------------------------


class _FTPS(ftplib.FTP_TLS):
    """FTPS that resumes the control connection's TLS session on the data connection.

    Many servers (vsftpd, ProFTPD, FileZilla Server) insist on it and drop the transfer
    otherwise. The standard library opens a fresh session every time.
    """

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


class FtpTransport(Transport):
    def __init__(self, config: dict, secret: str):
        self.root = config.get("root") or ""
        host, port = config["host"], int(config.get("port") or 21)
        try:
            # create_default_context, not ftplib's own: that one checks no certificate, so the
            # password would go to whoever answered.
            self.ftp = (
                _FTPS(context=ssl.create_default_context(), timeout=_TIMEOUT)
                if config["protocol"] == "ftps"
                else ftplib.FTP(timeout=_TIMEOUT)
            )
            self.ftp.connect(host, port)
            self.ftp.login(config.get("username") or "", secret)
            if config["protocol"] == "ftps":
                self.ftp.prot_p()
        except ssl.SSLCertVerificationError as err:
            raise PublishError(certificate_problem(err, host)) from err
        except ftplib.error_perm as err:
            raise PublishError(f"The FTP server refused the sign-in: {err}") from err
        except ftplib.all_errors as err:
            raise PublishError(f"Could not reach the FTP server at {host}: {err}", transient=True) from err

    def _full(self, path: str) -> str:
        return posixpath.join(self.root, path) if self.root else path

    def read(self, path: str) -> bytes | None:
        full, buffer = self._full(path), io.BytesIO()
        try:
            self.ftp.retrbinary(f"RETR {full}", buffer.write)
            return buffer.getvalue()
        except ftplib.error_perm as err:
            # 550 covers both "no such file" and "not allowed to read it", and mistaking the
            # second for the first would overwrite somebody's page. The listing tells them apart.
            if self._listed(full):
                raise PublishError(f"The FTP account is not allowed to read {full}: {err}") from err
            return None
        except ftplib.all_errors as err:
            raise PublishError(f"The FTP connection failed while reading {full}: {err}", transient=True) from err

    def _listed(self, full: str) -> bool:
        folder, name = posixpath.split(full)
        try:
            names = self.ftp.nlst(folder) if folder else self.ftp.nlst()
        except ftplib.error_perm:
            return False  # an empty or missing folder
        except ftplib.all_errors as err:
            raise PublishError(f"The FTP connection failed while listing {folder}: {err}", transient=True) from err
        return any(posixpath.basename(entry) == name for entry in names)

    def write(self, path: str, data: bytes) -> None:
        full = self._full(path)
        folder = posixpath.dirname(full)
        try:
            built = "/" if folder.startswith("/") else ""
            for part in filter(None, folder.split("/")):
                built = posixpath.join(built, part)
                try:
                    self.ftp.mkd(built)
                except ftplib.error_perm:
                    pass  # already there; if it is not, the upload below says so
            self.ftp.storbinary(f"STOR {full}", io.BytesIO(data))
        except ftplib.error_perm as err:
            raise PublishError(f"The FTP server would not save {full}: {err}") from err
        except ftplib.all_errors as err:
            raise PublishError(f"The FTP connection failed while saving {full}: {err}", transient=True) from err

    def list(self, path: str) -> list[Entry] | None:
        full = self._full(path).rstrip("/") or self.root
        try:
            try:
                found = list(self.ftp.mlsd(full, facts=["type", "size", "modify"]))
            except ftplib.error_perm as err:
                if str(err)[:3] not in ("500", "501", "502", "504"):
                    return None
                return self._list_by_name(full)
            return [
                Entry(
                    name, facts.get("type", "").lower() == "dir",
                    int(facts["size"]) if facts.get("size", "").isdigit() else None, _mlsd_time(facts.get("modify", "")),
                )
                for name, facts in found
                if facts.get("type", "").lower() not in ("cdir", "pdir") and name not in (".", "..")
            ]
        except ftplib.all_errors as err:
            raise PublishError(
                f"The FTP connection failed while listing {full or 'the site'}: {err}", transient=True
            ) from err

    def _list_by_name(self, full: str) -> list[Entry] | None:
        """For servers older than MLSD, which only give names: a folder is what can be entered."""
        try:
            names = self.ftp.nlst(full) if full else self.ftp.nlst()
        except ftplib.error_perm as err:
            # Some answer 550 for an empty folder as well as for a missing one.
            return [] if "no files" in str(err).lower() else None
        home, found = self.ftp.pwd(), []
        for name in dict.fromkeys(posixpath.basename(n.rstrip("/")) for n in names):
            if name in ("", ".", ".."):
                continue
            is_folder = False
            if not posixpath.splitext(name)[1]:
                try:
                    self.ftp.cwd(posixpath.join(full, name))
                    is_folder = True
                    self.ftp.cwd(home)
                except ftplib.error_perm:
                    pass
            found.append(Entry(name, is_folder))
        return found

    def delete(self, path: str) -> None:
        full = self._full(path)
        try:
            self.ftp.delete(full)
        except ftplib.error_perm as err:
            raise PublishError(f"The FTP server would not delete {full}: {err}") from err
        except ftplib.all_errors as err:
            raise PublishError(f"The FTP connection failed while deleting {full}: {err}", transient=True) from err

    def close(self) -> None:
        try:
            self.ftp.quit()
        except ftplib.all_errors:
            self.ftp.close()


# OpenSSL's verify codes for the failures a web host's FTPS server is likely to give.
_CERT_EXPIRED = 10
_CERT_UNTRUSTED = (18, 19, 20, 21)  # self-signed, or from an authority this computer doesn't know
_CERT_WRONG_NAME = (62, 64)  # host name, or IP address, not on the certificate


def certificate_problem(err: ssl.SSLCertVerificationError, host: str) -> str:
    """Why the FTPS certificate was refused, with the fix that fits that reason."""
    code = getattr(err, "verify_code", None)
    if code in _CERT_WRONG_NAME:
        return (
            f"The FTPS server's security certificate does not match {host}. Many hosts issue it for "
            "the server's own name; use the FTP host name shown in your hosting panel."
        )
    if code == _CERT_EXPIRED:
        return "The FTPS server's security certificate has expired. Ask your host to renew it, then verify the site again."
    if code in _CERT_UNTRUSTED:
        return (
            "The FTPS server's security certificate is not from a recognised authority (it may be self-signed), "
            "so the app will not send your password to it. Ask your host about it, or connect with SFTP if they offer it."
        )
    return f"The FTPS server's security certificate could not be checked ({getattr(err, 'verify_message', err)})."


def _mlsd_time(raw: str) -> str | None:
    try:
        return datetime.strptime(raw[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).isoformat()
    except ValueError:
        return None


# --- SFTP -------------------------------------------------------------------


def _private_key(text: str):
    import paramiko

    for kind in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
        try:
            return kind.from_private_key(io.StringIO(text.strip() + "\n"))
        except paramiko.PasswordRequiredException as err:
            raise PublishError("That private key is protected by a passphrase. Use one without a passphrase.") from err
        except (paramiko.SSHException, ValueError):
            continue
    raise PublishError("That private key could not be read. Paste the whole file, including its first and last lines.")


class SftpTransport(Transport):
    """Pins the server's host key the first time it connects and refuses a different one later."""

    def __init__(self, config: dict, secret: str):
        # Imported here so the rest of the app, and CI, work without it installed.
        import paramiko

        self._ssh_error = paramiko.SSHException
        self.root = config.get("root") or ""
        host, port = config["host"], int(config.get("port") or 22)
        key = _private_key(secret) if secret.lstrip().startswith("-----BEGIN") else None
        self._transport = None
        try:
            sock = socket.create_connection((host, port), timeout=_TIMEOUT)
            self._transport = paramiko.Transport(sock)
            self._transport.banner_timeout = self._transport.auth_timeout = _TIMEOUT
            self._transport.start_client(timeout=_TIMEOUT)
            server_key = self._transport.get_remote_server_key()
            digest = base64.b64encode(hashlib.sha256(server_key.asbytes()).digest()).decode().rstrip("=")
            self.host_key = f"SHA256:{digest}"
            pinned = config.get("hostKey")
            # Before authenticating: the whole point is not to send the password to a stranger.
            if pinned and pinned != self.host_key:
                raise PublishError(
                    f"{host} identified itself with a different key than when you connected it. If your host "
                    "moved or rebuilt the server, edit this site and verify it again. If not, do not continue."
                )
            username = config.get("username") or ""
            if key is not None:
                self._transport.auth_publickey(username, key)
            else:
                self._transport.auth_password(username, secret)
            self.sftp = paramiko.SFTPClient.from_transport(self._transport)
            self.sftp.get_channel().settimeout(_TIMEOUT)
        except PublishError:
            self.close()
            raise
        except paramiko.AuthenticationException as err:
            self.close()
            raise PublishError("The SFTP server refused the sign-in. Check the username and password or key.") from err
        except (OSError, EOFError, paramiko.SSHException) as err:
            self.close()
            raise PublishError(f"Could not reach the SFTP server at {host}: {err}", transient=True) from err

    def _full(self, path: str) -> str:
        return posixpath.join(self.root, path) if self.root else path

    def _failed(self, action: str, full: str, err: Exception) -> PublishError:
        # A status reply from the server arrives as a plain OSError; a lost connection is one
        # of its subclasses, or an SSH error.
        lost = isinstance(err, (ConnectionError, TimeoutError, EOFError, self._ssh_error))
        return PublishError(f"The SFTP server could not {action} {full}: {err}", transient=lost)

    def read(self, path: str) -> bytes | None:
        full = self._full(path)
        try:
            with self.sftp.open(full, "rb") as handle:
                return handle.read()
        except FileNotFoundError:
            return None
        except (OSError, EOFError, self._ssh_error) as err:
            raise self._failed("read", full, err) from err

    def write(self, path: str, data: bytes) -> None:
        full = self._full(path)
        folder = posixpath.dirname(full)
        try:
            built = "/" if folder.startswith("/") else ""
            for part in filter(None, folder.split("/")):
                built = posixpath.join(built, part)
                try:
                    self.sftp.stat(built)
                except FileNotFoundError:
                    self.sftp.mkdir(built)
            with self.sftp.open(full, "wb") as handle:
                handle.write(data)
        except (OSError, EOFError, self._ssh_error) as err:
            raise self._failed("save", full, err) from err

    def list(self, path: str) -> list[Entry] | None:
        full = self._full(path).rstrip("/") or self.root or "."
        try:
            found = []
            for item in self.sftp.listdir_attr(full):
                mode = item.st_mode or 0
                if stat.S_ISLNK(mode):
                    try:
                        mode = self.sftp.stat(posixpath.join(full, item.filename)).st_mode or 0
                    except FileNotFoundError:
                        continue  # a link to nowhere
                when = datetime.fromtimestamp(item.st_mtime, timezone.utc).isoformat() if item.st_mtime else None
                found.append(Entry(item.filename, stat.S_ISDIR(mode), item.st_size, when))
            return found
        except FileNotFoundError:
            return None
        except (OSError, EOFError, self._ssh_error) as err:
            raise self._failed("list", full, err) from err

    def delete(self, path: str) -> None:
        full = self._full(path)
        try:
            self.sftp.remove(full)
        except (OSError, EOFError, self._ssh_error) as err:
            raise self._failed("delete", full, err) from err

    def close(self) -> None:
        if self._transport is not None:
            self._transport.close()


# --- GitHub -----------------------------------------------------------------


class GithubTransport(Transport):
    deploys_later = True

    def __init__(self, config: dict, secret: str):
        self.root = (config.get("root") or "").strip("/")
        self.branch = config.get("branch") or "main"
        self.repo = config["repo"]
        #: What the next commit changes. None is a deletion.
        self._pending: dict[str, bytes | None] = {}
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {secret}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "MrAIMarketer/1.0",
            }
        )

    def _call(self, method: str, path: str, *, missing_ok: bool = False, **kwargs) -> requests.Response | None:
        try:
            response = self._session.request(
                method, f"{GITHUB_API}/repos/{self.repo}{path}", timeout=_TIMEOUT, allow_redirects=False, **kwargs
            )
        except requests.RequestException as err:
            raise PublishError(f"Could not reach GitHub: {err}", transient=True) from err
        if response.ok:
            return response
        if response.status_code == 404 and missing_ok:
            return None
        try:
            detail = response.json().get("message", "")
        except ValueError:
            detail = ""
        limited = response.status_code == 429 or response.headers.get("X-RateLimit-Remaining") == "0"
        if response.status_code in (401, 403, 404) and not limited:
            raise PublishError(
                f"GitHub refused access to {self.repo} (branch {self.branch}). The token needs "
                f"“Contents: read and write” on that repository. ({detail or response.status_code})"
            )
        raise PublishError(
            f"GitHub answered {response.status_code}: {detail}",
            # 422 on the final ref update means the branch moved while this was being built.
            transient=limited or response.status_code >= 500 or (method == "PATCH" and response.status_code == 422),
        )

    def _full(self, path: str) -> str:
        return f"{self.root}/{path}" if self.root else path

    def read(self, path: str) -> bytes | None:
        full = self._full(path)
        if full in self._pending:
            return self._pending[full]
        response = self._call(
            "GET",
            f"/contents/{quote(full)}",
            missing_ok=True,
            params={"ref": self.branch},
            headers={"Accept": "application/vnd.github.raw+json"},
        )
        if response is None:
            # A token without access also gets 404 here, which would read as "no such file".
            self._call("GET", f"/git/ref/heads/{quote(self.branch)}")
            return None
        return response.content

    def write(self, path: str, data: bytes) -> None:
        self._pending[self._full(path)] = data

    def list(self, path: str) -> list[Entry] | None:
        full = self._full(path).strip("/")
        response = self._call(
            "GET", f"/contents/{quote(full)}" if full else "/contents", missing_ok=True, params={"ref": self.branch}
        )
        if response is None:
            self._call("GET", f"/git/ref/heads/{quote(self.branch)}")  # see read()
            return None
        found = response.json()
        if not isinstance(found, list):
            return None  # a file, not a folder
        return [Entry(i["name"], i["type"] == "dir", i.get("size")) for i in found]

    def delete(self, path: str) -> None:
        self._pending[self._full(path)] = None

    def commit(self, message: str) -> None:
        if not self._pending:
            return
        head = self._call("GET", f"/git/ref/heads/{quote(self.branch)}").json()["object"]["sha"]
        base = self._call("GET", f"/git/commits/{head}").json()["tree"]["sha"]
        tree = []
        for path, data in self._pending.items():
            if data is None:
                tree.append({"path": path, "mode": "100644", "type": "blob", "sha": None})
                continue
            blob = self._call(
                "POST", "/git/blobs", json={"content": base64.b64encode(data).decode(), "encoding": "base64"}
            ).json()
            tree.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        made = self._call("POST", "/git/trees", json={"base_tree": base, "tree": tree}).json()["sha"]
        commit = self._call("POST", "/git/commits", json={"message": message, "tree": made, "parents": [head]}).json()
        # Never forced. If somebody pushed meanwhile this is refused and the post is retried
        # on top of their work rather than over it.
        self._call("PATCH", f"/git/refs/heads/{quote(self.branch)}", json={"sha": commit["sha"], "force": False})
        self._pending.clear()

    def close(self) -> None:
        self._session.close()


def open_transport(config: dict, secret: str) -> Transport:
    protocol = config["protocol"]
    if protocol in ("ftp", "ftps"):
        return FtpTransport(config, secret)
    if protocol == "sftp":
        return SftpTransport(config, secret)
    if protocol == "github":
        return GithubTransport(config, secret)
    raise PublishError(f"Unknown connection type '{protocol}'.")

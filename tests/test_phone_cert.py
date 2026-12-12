"""scripts/phone-cert.sh: the certificate a phone trusts to install the app over https."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "phone-cert.sh"
BASH = shutil.which("bash")
OPENSSL = shutil.which("openssl")
ADDRESS = "192.168.1.20"
FILES = {"server-key.pem", "server.pem", "sports-tools-ca.crt"}

pytestmark = pytest.mark.skipif(
    BASH is None or OPENSSL is None, reason="the script needs bash and openssl"
)


def run(home: Path, *args: str) -> subprocess.CompletedProcess[str]:
    assert BASH is not None
    return subprocess.run(  # noqa: S603 - the repository's own script, with test inputs
        [BASH, str(SCRIPT), *args],
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        text=True,
        check=False,
    )


def openssl(*args: str) -> str:
    assert OPENSSL is not None
    done = subprocess.run(  # noqa: S603 - openssl on files the test made
        [OPENSSL, *args], capture_output=True, text=True, check=True
    )
    return done.stdout


def tls(home: Path) -> Path:
    return home / ".config" / "sports-tools" / "tls"


def permitted(authority: Path) -> list[str]:
    """The names an authority may vouch for, as openssl prints its name constraints."""
    text = openssl("x509", "-in", str(authority), "-noout", "-ext", "nameConstraints")
    assert "Excluded" not in text
    return [line.strip() for line in text.split("Permitted:")[1].splitlines() if line.strip()]


def sign(folder: Path, name: str, alt_name: str, subject: str = "/CN=Sports Tools") -> Path:
    """A server certificate for `alt_name`, signed with the authority in `folder`."""
    request, extensions = folder / f"{name}.csr", folder / f"{name}.ext"
    curve = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes"]
    openssl(
        "req",
        *curve,
        "-keyout",
        str(folder / f"{name}.key"),
        "-out",
        str(request),
        "-subj",
        subject,
    )
    extensions.write_text(f"subjectAltName={alt_name}\nextendedKeyUsage=serverAuth\n")
    certificate = folder / f"{name}.pem"
    openssl(
        "x509",
        "-req",
        "-in",
        str(request),
        "-CA",
        str(folder / "ca.crt"),
        "-CAkey",
        str(folder / "ca.key"),
        "-CAcreateserial",
        "-out",
        str(certificate),
        "-days",
        "1",
        "-extfile",
        str(extensions),
    )
    return certificate


def test_it_makes_an_authority_for_the_one_address_and_drops_its_key(tmp_path: Path) -> None:
    done = run(tmp_path, ADDRESS)

    assert done.returncode == 0, done.stderr
    folder = tls(tmp_path)
    assert {path.name for path in folder.iterdir()} == FILES
    assert folder.stat().st_mode & 0o777 == 0o700
    assert (folder / "server-key.pem").stat().st_mode & 0o777 == 0o600
    authority = str(folder / "sports-tools-ca.crt")
    constraints = openssl("x509", "-in", authority, "-noout", "-ext", "nameConstraints")
    assert "critical" in constraints
    assert permitted(folder / "sports-tools-ca.crt") == [
        f"IP:{ADDRESS}/255.255.255.255",
        "DNS:invalid",
    ]
    server = str(folder / "server.pem")
    alt_names = openssl("x509", "-in", server, "-noout", "-ext", "subjectAltName")
    assert f"IP Address:{ADDRESS}" in alt_names
    openssl("verify", "-x509_strict", "-purpose", "sslserver", "-CAfile", authority, server)
    assert f"--tls-cert {folder}/server.pem" in done.stdout


def test_its_name_constraints_refuse_any_other_address_or_name(tmp_path: Path) -> None:
    # The script's authority has no key left, so one with the same constraints signs here.
    run(tmp_path, ADDRESS)
    constraints = ",".join(
        f"permitted;{name}" for name in permitted(tls(tmp_path) / "sports-tools-ca.crt")
    )
    folder = tmp_path / "same"
    folder.mkdir()
    openssl(
        "req",
        "-x509",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-nodes",
        "-keyout",
        str(folder / "ca.key"),
        "-out",
        str(folder / "ca.crt"),
        "-days",
        "1",
        "-subj",
        "/CN=test authority",
        "-addext",
        "basicConstraints=critical,CA:TRUE,pathlen:0",
        "-addext",
        "keyUsage=critical,keyCertSign,cRLSign",
        "-addext",
        f"nameConstraints=critical,{constraints}",
    )

    def verify(certificate: Path) -> None:
        openssl(
            "verify",
            "-x509_strict",
            "-purpose",
            "sslserver",
            "-CAfile",
            str(folder / "ca.crt"),
            str(certificate),
        )

    verify(sign(folder, "ours", f"IP:{ADDRESS}"))
    for name, alt_name in [
        ("site", "DNS:example.com"),
        ("local", "DNS:localhost"),
        ("other", "IP:192.168.1.21"),
    ]:
        with pytest.raises(subprocess.CalledProcessError):
            verify(sign(folder, name, alt_name, subject="/CN=x"))


def test_it_clears_what_a_killed_run_left_behind(tmp_path: Path) -> None:
    left = tls(tmp_path) / ".new.AbC123"
    left.mkdir(parents=True)
    (left / "ca-key.pem").write_text("a key a killed run left\n")

    done = run(tmp_path, ADDRESS)

    assert done.returncode == 0, done.stderr
    assert {path.name for path in tls(tmp_path).iterdir()} == FILES


def test_it_keeps_certificates_that_are_already_there(tmp_path: Path) -> None:
    run(tmp_path, ADDRESS)
    before = (tls(tmp_path) / "sports-tools-ca.crt").read_bytes()

    done = run(tmp_path, "10.0.0.9")

    assert done.returncode == 1
    assert "already holds" in done.stderr
    assert (tls(tmp_path) / "sports-tools-ca.crt").read_bytes() == before


@pytest.mark.parametrize("args", [(), ("192.168.1.256",), ("phone.local",), (ADDRESS, "extra")])
def test_it_takes_one_ipv4_address(tmp_path: Path, args: tuple[str, ...]) -> None:
    done = run(tmp_path, *args)

    assert done.returncode == 2
    assert "usage: scripts/phone-cert.sh ADDRESS" in done.stderr
    assert not tls(tmp_path).exists()

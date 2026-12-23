"""A private CA that may only sign `.local` names, and the certificates it signs for the devices' Syncthing web UIs.
Kept in the data folder, never in storage: the CA's certificate is trusted on the machines that browse to the devices."""
import datetime
import ipaddress
import os
import re
import shlex
import subprocess
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from . import android_mdns, onepassword, store, ui, usersettings

CA_CERT = "local-ca.crt"
CA_KEY = "local-ca.key"
CA_NAME = "sync-roms local CA"
CA_DAYS = 3650
CERT_DAYS = 825
RENEW_DAYS = 30


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _paths():
    base = store.data_dir()
    return os.path.join(base, CA_CERT), os.path.join(base, CA_KEY)


def ca_cert_path():
    """The local CA certificate's path."""
    return _paths()[0]


def _pem_cert(cert):
    return cert.public_bytes(serialization.Encoding.PEM)


def _pem_key(key):
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _write(path, data, mode):
    """Write PEM bytes atomically with these permission bits."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    store.write_bytes(path, data, mode=mode)


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def load():
    """(certificate, private key) of the CA, or None when its files aren't there. Raises ValueError when they can't be read."""
    crt, key = _paths()
    if not (os.path.exists(crt) and os.path.exists(key)):
        return None
    try:
        return x509.load_pem_x509_certificate(_read(crt)), serialization.load_pem_private_key(_read(key), None)
    except ValueError as e:
        raise ValueError(f"{crt} or {key} can't be read ({e}): restore them, or move both away to make a new CA") from e


def ensure_ca():
    """(certificate, key, made): the CA, made when there is none. Raises when only one of its two files exists."""
    crt, key_path = _paths()
    have = [os.path.exists(crt), os.path.exists(key_path)]
    if any(have) and not all(have):
        raise RuntimeError(f"Only one of {crt} and {key_path} exists: restore the other, or move this one away to make a new CA")
    loaded = load()
    if loaded:
        return (*loaded, False)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, CA_NAME)])
    now = _now()
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=CA_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
            .add_extension(x509.NameConstraints([x509.DNSName("local")], [
                x509.IPAddress(ipaddress.ip_network("0.0.0.0/0")), x509.IPAddress(ipaddress.ip_network("::/0"))]), True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
            .sign(key, hashes.SHA256()))
    _write(key_path, _pem_key(key), 0o600)
    _write(crt, _pem_cert(cert), 0o644)
    return cert, key, True


def card_host(card_name):
    """The mDNS name (without `.local`) a card's device answers to: spruceOS's own normalization on a spruce card."""
    if store.saved_card(card_name).get("layout") != "spruce":
        return android_mdns.host(card_name)
    name = re.sub(r"[^a-z0-9-]", "", card_name.lower().replace(" ", "-")).strip("-")
    return name[:63].rstrip("-")


_NO_HOST = set()  # the cards already warned about by usable_host


def usable_host(card_name):
    """card_host(card_name), or None with a warning (once per card and run) when the card's name leaves no host name."""
    host = card_host(card_name)
    if not host and card_name not in _NO_HOST:
        _NO_HOST.add(card_name)
        ui.warn(f"The card name {card_name!r} has no letter or digit for a device name: its .local name and certificate are skipped (rename the card)")
    return host or None


def cert_paths(host):
    """(certificate path, key path) of a device's certificate."""
    base = os.path.join(store.data_dir(), "certs", f"{host}.local")
    return base + ".crt", base + ".key"


def _issued_by(cert, ca):
    """Whether the CA signed cert."""
    try:
        cert.verify_directly_issued_by(ca)
    except Exception:
        return False
    return cert.issuer == ca.subject


def _saved(host, ca):
    """(cert PEM, key PEM) saved for host when the CA issued it and it has more than RENEW_DAYS left, else None."""
    crt, key = cert_paths(host)
    if not (os.path.exists(crt) and os.path.exists(key)):
        return None
    pem = _read(crt)
    try:
        cert = x509.load_pem_x509_certificate(pem)
        mine = serialization.load_pem_private_key(_read(key), None).public_key()
    except ValueError:
        return None
    spki = serialization.PublicFormat.SubjectPublicKeyInfo
    pair = mine.public_bytes(serialization.Encoding.DER, spki) == cert.public_key().public_bytes(serialization.Encoding.DER, spki)
    if pair and _issued_by(cert, ca) and cert.not_valid_after_utc - _now() > datetime.timedelta(days=RENEW_DAYS):
        return pem, _read(key)
    return None


def saved_device_cert(host):
    """The saved certificate PEM of `<host>.local`, None when there is none."""
    crt = cert_paths(host)[0]
    return _read(crt) if os.path.exists(crt) else None


def fork_bundle(pem):
    """Syncthing-Fork's `https-cert.pem`: the CA, which Fork pins, labeled `X509 CERTIFICATE` so Go serves only the leaf `pem` after it."""
    ca = _pem_cert(x509.load_pem_x509_certificate(_read(ca_cert_path())))
    return ca.replace(b" CERTIFICATE-----", b" X509 CERTIFICATE-----") + pem


def ensure_device_cert(host, renew=False):
    """(certificate PEM, key PEM, made, ca_made) for `<host>.local`, signed by the CA (made first when there is none): made when a new certificate was written (always with `renew`), ca_made when this call made the CA."""
    ca, ca_key, ca_made = ensure_ca()
    saved = None if renew else _saved(host, ca)
    if saved:
        return (*saved, False, ca_made)
    key = ec.generate_private_key(ec.SECP256R1())
    fqdn = f"{host}.local"
    now = _now()
    cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, fqdn)]))
            .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=CERT_DAYS))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(fqdn)]), False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), True)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), False)
            .sign(ca_key, hashes.SHA256()))
    crt_path, key_path = cert_paths(host)
    pem_cert, pem_key = _pem_cert(cert), _pem_key(key)
    _write(key_path, pem_key, 0o600)
    _write(crt_path, pem_cert, 0o644)
    return pem_cert, pem_key, True, ca_made


KEYCHAIN = "~/Library/Keychains/login.keychain-db"


def _fingerprint(cert):
    digest = cert.fingerprint(hashes.SHA256()).hex().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


def _trust_command(crt):
    return f"security add-trusted-cert -r trustRoot -p ssl -k {KEYCHAIN} {shlex.quote(crt)}"


def trust_directions():
    """The lines saying how to trust the CA on the computer sync-roms runs on."""
    crt = shlex.quote(_paths()[0])
    if sys.platform == "darwin":
        lines = ["On this Mac: `sync-roms config ca` offers to add it to your login keychain; by hand:",
                 f"  {_trust_command(_paths()[0])}", "Safari and Chrome use the keychain."]
    elif sys.platform == "win32":
        lines = [f"On this PC: certutil -user -addstore Root {crt}"]
    else:
        lines = [f"System store (Arch, SteamOS, Fedora): sudo trust anchor --store {crt}",
                 f"System store (Debian, Ubuntu): sudo cp {crt} /usr/local/share/ca-certificates/sync-roms-local-ca.crt && sudo update-ca-certificates",
                 "Chrome and Chromium keep their own store (libnss3-tools or nss): "
                 + f'certutil -d sql:$HOME/.pki/nssdb -A -t C,, -n "{CA_NAME}" -i {crt}']
    return lines + ["Firefox keeps its own list: Settings > Privacy & Security > Certificates > View Certificates > Authorities > Import, trusted for websites.",
                    "On other devices you browse from, install local-ca.crt as a CA certificate."]


def made_ca_hint():
    """What is printed when a command made the CA: where it is and how to trust it here."""
    return "\n".join([ui.yellow(f"Made the local CA: {_paths()[0]}")] + ["  " + line for line in trust_directions()])


def _print_directions(lines=None):
    for line in lines or trust_directions():
        print(ui.dim(line))


def _trust_on_mac(crt):
    """Offer to add the CA to the login keychain unless macOS already trusts it."""
    if subprocess.run(["security", "verify-cert", "-c", crt, "-p", "ssl"], capture_output=True).returncode == 0:
        print(ui.dim("Already trusted on this Mac."))
        return _print_directions(trust_directions()[-2:])
    if not ui.has_terminal() or ui.ASSUME_YES or not ui.confirm(
            "Trust it on this Mac (adds it to your login keychain; macOS asks for your password)?", default=True):
        return _print_directions()
    result = subprocess.run(["security", "add-trusted-cert", "-r", "trustRoot", "-p", "ssl", "-k", os.path.expanduser(KEYCHAIN), crt],
                            capture_output=True)
    if result.returncode:
        ui.warn(f"Couldn't trust it: {result.stderr.decode(errors='replace').strip() or 'security failed'}")
        return _print_directions()
    print(ui.green("✅ Trusted on this Mac"))
    _print_directions(trust_directions()[-2:])


def run_ca():
    """`config ca`: make the CA when there is none, then help trust it on this Mac."""
    try:
        cert, _, made = ensure_ca()
    except (RuntimeError, ValueError) as e:
        ui.fail(str(e), 1)
    crt = _paths()[0]
    print(ui.green(f"✅ Made the local CA: {crt}") if made else f"Local CA: {crt}")
    print(f"SHA-256 {_fingerprint(cert)}")
    print(ui.dim("The key never leaves this machine except through `sync-roms config push`."))
    if sys.platform == "darwin":
        _trust_on_mac(crt)
    else:
        _print_directions()
    return 0


def run_cert(card):
    """`config cert CARD`: make (or reuse) the card's device certificate."""
    host = usable_host(card)
    if host is None:
        return 1
    try:
        pem, _, made, ca_made = ensure_device_cert(host)
    except (RuntimeError, ValueError) as e:
        ui.fail(str(e), 1)
    crt = cert_paths(host)[0]
    if made:
        print(ui.green(f"✅ Made a certificate for {host}.local: {crt}"))
    else:
        until = x509.load_pem_x509_certificate(pem).not_valid_after_utc.date().isoformat()
        print(f"Certificate for {host}.local: {crt} (valid until {until})")
    if ca_made:
        print(made_ca_hint())
    onepassword.add_websites([host])
    return 0


def saved_hosts():
    """The hosts of the saved device certificates (`certs/<host>.local.crt`), sorted."""
    try:
        names = os.listdir(os.path.join(store.data_dir(), "certs"))
    except FileNotFoundError:
        return []
    return sorted(name[:-len(".local.crt")] for name in names if name.endswith(".local.crt") and len(name) > len(".local.crt"))


def run_1password():
    """`config 1password`: add every saved device certificate's web UI address to the 1Password item."""
    if not usersettings.load_settings().get(onepassword.SETTING):
        ui.fail(f"No 1Password item set: `sync-roms config set {onepassword.SETTING} <the item's private link>` (Copy private link in 1Password)", 1)
    hosts = saved_hosts()
    if not hosts:
        print(ui.dim("No device certificates yet: `sync-roms config cert CARD` makes one"))
        return 0
    return 0 if onepassword.add_websites(hosts) else 1


def _left(cert):
    """(expiry date text, time-left text, expired) of a certificate, in whole days."""
    secs = (cert.not_valid_after_utc - _now()).total_seconds()
    days = int(abs(secs) // 86400)
    unit = "day" if days == 1 else "days"
    when = "today" if days == 0 else f"in {days} {unit}" if secs >= 0 else f"expired {days} {unit} ago"
    return cert.not_valid_after_utc.date().isoformat(), when, secs < 0


def run_certs():
    """`config certs`: list the CA and every saved device certificate with when each expires. Reads only."""
    crt, key = _paths()
    ca, problem = None, None
    if os.path.exists(crt) != os.path.exists(key):
        problem = f"Only one of {crt} and {key} exists: restore the other, or move this one away to make a new CA"
    else:
        try:
            loaded = load()
            ca = loaded[0] if loaded else None
        except (ValueError, OSError) as e:
            problem = str(e)
    if problem:
        ui.warn(problem)
    elif ca is None:
        print(ui.dim("No local CA yet: `sync-roms config ca` makes one"))
    hosts = saved_hosts()
    width = max([len("local CA")] + [len(f"{h}.local") for h in hosts])
    if ca is not None:
        date, when, expired = _left(ca)
        print(f"{'local CA':<{width}}  {date}  {when}" + (f"  {ui.red('expired')}" if expired else "") + f"  {ui.dim(_paths()[0])}")
    if not hosts:
        print(ui.dim("No device certificates yet: `sync-roms config cert CARD` makes one"))
        return 0
    for host in hosts:
        label = f"{host}.local"
        try:
            cert = x509.load_pem_x509_certificate(_read(cert_paths(host)[0]))
        except (ValueError, OSError):
            print(f"{label:<{width}}  {ui.red("can't be read")}")
            continue
        date, when, expired = _left(cert)
        notes = []
        if expired:
            notes.append(ui.red("expired"))
        elif cert.not_valid_after_utc - _now() <= datetime.timedelta(days=RENEW_DAYS):
            notes.append(ui.yellow("due for renewal"))
        if ca is None or not _issued_by(cert, ca):
            notes.append(ui.yellow("not signed by the local CA"))
        print(f"{label:<{width}}  {date}  {when}" + "".join(f"  {n}" for n in notes))
    return 0

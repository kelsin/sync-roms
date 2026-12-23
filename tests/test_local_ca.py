import contextlib
import datetime
import io
import os
import shlex
import ssl
import stat
import subprocess
import sys
import unittest
from unittest import mock

import helpers
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from sync_roms import local_ca, store, ui


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


class Ca(helpers.DataDir):
    def test_ensure_ca_makes_constrained_ca(self):
        cert, key, made = local_ca.ensure_ca()
        self.assertTrue(made)
        ext = {type(e.value): e for e in cert.extensions}
        basic = cert.extensions.get_extension_for_class(x509.BasicConstraints)
        self.assertTrue(basic.critical)
        self.assertEqual((basic.value.ca, basic.value.path_length), (True, 0))
        usage = cert.extensions.get_extension_for_class(x509.KeyUsage)
        self.assertTrue(usage.critical)
        self.assertEqual((usage.value.key_cert_sign, usage.value.crl_sign, usage.value.digital_signature), (True, True, False))
        names = cert.extensions.get_extension_for_class(x509.NameConstraints)
        self.assertTrue(names.critical)
        self.assertEqual(names.value.permitted_subtrees, [x509.DNSName("local")])
        self.assertEqual(sorted(str(n) for n in names.value.excluded_subtrees), sorted([
            str(x509.IPAddress(__import__("ipaddress").ip_network("0.0.0.0/0"))),
            str(x509.IPAddress(__import__("ipaddress").ip_network("::/0")))]))
        self.assertIn(x509.SubjectKeyIdentifier, ext)
        eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage)
        self.assertFalse(eku.critical)
        self.assertEqual(list(eku.value), [x509.oid.ExtendedKeyUsageOID.SERVER_AUTH])
        self.assertEqual(cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value, "sync-roms local CA")
        self.assertEqual((cert.not_valid_after_utc - cert.not_valid_before_utc).days, 3650)
        self.assertIsInstance(key.curve, ec.SECP256R1)
        if sys.platform != "win32":  # Windows has no POSIX modes
            self.assertEqual(mode(self.path(local_ca.CA_KEY)), 0o600)
            self.assertEqual(mode(self.path(local_ca.CA_CERT)), 0o644)

    def test_second_call_is_a_noop(self):
        cert, _, _ = local_ca.ensure_ca()
        again, _, made = local_ca.ensure_ca()
        self.assertFalse(made)
        self.assertEqual(again, cert)
        self.assertEqual(local_ca.load()[0], cert)

    def test_load_none_without_files(self):
        self.assertIsNone(local_ca.load())

    def test_half_a_ca_raises(self):
        local_ca.ensure_ca()
        os.remove(self.path(local_ca.CA_KEY))
        with self.assertRaises(RuntimeError):
            local_ca.ensure_ca()
        self.assertFalse(os.path.exists(self.path(local_ca.CA_KEY)))

    def test_damaged_ca_raises_value_error_naming_its_files(self):
        local_ca.ensure_ca()
        with open(self.path(local_ca.CA_CERT), "w") as f:
            f.write("garbage")
        with self.assertRaisesRegex(ValueError, "local-ca.crt"):
            local_ca.ensure_ca()


class DeviceCert(helpers.DataDir):
    def test_makes_ca_and_signs(self):
        crt, key, made, ca_made = local_ca.ensure_device_cert("pocketnova")
        self.assertTrue(made)
        self.assertTrue(ca_made)
        self.assertTrue(os.path.exists(self.path(local_ca.CA_CERT)))
        cert = x509.load_pem_x509_certificate(crt)
        ca = local_ca.load()[0]
        self.assertEqual(cert.issuer, ca.subject)
        cert.verify_directly_issued_by(ca)
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        self.assertEqual(list(san), [x509.DNSName("pocketnova.local")])
        self.assertEqual(cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value, "pocketnova.local")
        self.assertEqual((cert.not_valid_after_utc - cert.not_valid_before_utc).days, 825)
        eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        self.assertEqual(list(eku), [x509.oid.ExtendedKeyUsageOID.SERVER_AUTH])
        basic = cert.extensions.get_extension_for_class(x509.BasicConstraints)
        self.assertTrue(basic.critical)
        self.assertFalse(basic.value.ca)
        self.assertTrue(cert.extensions.get_extension_for_class(x509.KeyUsage).value.digital_signature)
        cert.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier)
        self.assertIn(b"PRIVATE KEY", key)
        base = self.path("certs/pocketnova.local")
        if sys.platform != "win32":  # Windows has no POSIX modes
            self.assertEqual(mode(base + ".key"), 0o600)
            self.assertEqual(mode(base + ".crt"), 0o644)

    def test_reuses_valid_cert(self):
        first = local_ca.ensure_device_cert("pocketnova")
        again = local_ca.ensure_device_cert("pocketnova")
        self.assertEqual(again[2:], (False, False))
        self.assertEqual(again[:2], first[:2])

    def test_renew_makes_a_new_pair(self):
        first = local_ca.ensure_device_cert("pocketnova")
        again = local_ca.ensure_device_cert("pocketnova", renew=True)
        self.assertEqual(again[2:], (True, False))
        self.assertNotEqual(again[0], first[0])
        self.assertEqual(local_ca.ensure_device_cert("pocketnova")[:2], again[:2])

    def test_fork_bundle_is_the_pinned_ca_then_the_leaf(self):
        leaf = local_ca.ensure_device_cert("pocketnova")[0]
        ca = local_ca.load()[0]
        bundle = local_ca.fork_bundle(leaf)
        self.assertTrue(bundle.startswith(b"-----BEGIN X509 CERTIFICATE-----\n"))
        first = bundle[:bundle.index(b"-----BEGIN CERTIFICATE-----")].decode().replace("X509 CERTIFICATE", "CERTIFICATE")
        self.assertEqual(ssl.PEM_cert_to_DER_cert(first.strip()), ca.public_bytes(serialization.Encoding.DER))
        self.assertEqual(bundle.count(b"-----BEGIN CERTIFICATE-----"), 1)
        self.assertEqual(bundle[bundle.index(b"-----BEGIN CERTIFICATE-----"):], leaf)
        x509.load_pem_x509_certificate(leaf).verify_directly_issued_by(ca)

    def test_renews_when_expiring(self):
        first = local_ca.ensure_device_cert("pocketnova")
        later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=800)
        with mock.patch.object(local_ca, "_now", return_value=later):
            again = local_ca.ensure_device_cert("pocketnova")
        self.assertTrue(again[2])
        self.assertNotEqual(again[0], first[0])

    def test_renews_when_key_does_not_match_cert(self):
        first = local_ca.ensure_device_cert("pocketnova")
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        with open(local_ca.cert_paths("pocketnova")[1], "wb") as f:
            f.write(pem)
        again = local_ca.ensure_device_cert("pocketnova")
        self.assertEqual(again[2:], (True, False))
        self.assertNotEqual(again[0], first[0])
        self.assertNotEqual(again[1], pem)

    def test_renews_when_saved_cert_is_damaged(self):
        local_ca.ensure_device_cert("pocketnova")
        with open(local_ca.cert_paths("pocketnova")[0], "w") as f:
            f.write("-----BEGIN CERTIFICATE-----\nnot base64\n-----END CERTIFICATE-----\n")
        again = local_ca.ensure_device_cert("pocketnova")
        self.assertEqual(again[2:], (True, False))
        x509.load_pem_x509_certificate(again[0])

    def test_renews_when_other_ca(self):
        first = local_ca.ensure_device_cert("pocketnova")
        for name in (local_ca.CA_CERT, local_ca.CA_KEY):
            os.remove(self.path(name))
        again = local_ca.ensure_device_cert("pocketnova")
        self.assertTrue(again[2])
        self.assertNotEqual(again[0], first[0])

    def test_name_constraints_stop_other_domains(self):
        try:
            from cryptography.x509.verification import PolicyBuilder, Store
        except ImportError:
            self.skipTest("cryptography.x509.verification isn't available")
        ca, ca_key, _ = local_ca.ensure_ca()
        store_ = Store([ca])

        def leaf(name):
            key = ec.generate_private_key(ec.SECP256R1())
            now = datetime.datetime.now(datetime.timezone.utc)
            return (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
                    .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
                    .not_valid_before(now - datetime.timedelta(minutes=1)).not_valid_after(now + datetime.timedelta(days=30))
                    .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), False)
                    .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), False)
                    .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
                    .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), False)
                    .sign(ca_key, hashes.SHA256()))

        def verify(name):
            PolicyBuilder().store(store_).build_server_verifier(x509.DNSName(name)).verify(leaf(name), [])
        verify("pocketnova.local")
        with self.assertRaises(Exception):
            verify("www.google.com")


class CardHost(helpers.DataDir):
    def test_spruce_and_android(self):
        store.write_cards({"Odin SD": {"layout": "spruce"}, "RG35XX+": {"layout": "spruce"}, "Nova": {"layout": "esde"}, "Odin": {"layout": "esde"}})
        self.assertEqual(local_ca.card_host("Odin SD"), "odin-sd")
        self.assertEqual(local_ca.card_host("RG35XX+"), "rg35xx")
        self.assertEqual(local_ca.card_host("Nova"), "nova")
        self.assertEqual(local_ca.card_host("Odin SD2"), "odin-sd2")
        store.write_cards({"RG35XX+": {"layout": "esde"}})
        self.assertEqual(local_ca.card_host("RG35XX+"), "rg35xx-")

    def test_spruce_trims_and_cuts(self):
        store.write_cards({"-A  B-": {"layout": "spruce"}, "x" * 70: {"layout": "spruce"}, "x" * 62 + " y": {"layout": "spruce"}})
        self.assertEqual(local_ca.card_host("-A  B-"), "a--b")
        self.assertEqual(local_ca.card_host("x" * 70), "x" * 63)
        self.assertEqual(local_ca.card_host("x" * 62 + " y"), "x" * 62)


    def test_usable_host_warns_once_for_an_empty_host(self):
        store.write_cards({"日本": {"layout": "spruce"}, "Odin": {"layout": "spruce"}})
        err = io.StringIO()
        with mock.patch.object(local_ca, "_NO_HOST", set()), contextlib.redirect_stderr(err):
            self.assertEqual(local_ca.card_host("日本"), "")
            self.assertIsNone(local_ca.usable_host("日本"))
            self.assertIsNone(local_ca.usable_host("日本"))
            self.assertEqual(local_ca.usable_host("Odin"), "odin")
        self.assertEqual(err.getvalue().count("no letter or digit"), 1)


class Directions(helpers.DataDir):
    def directions(self, platform):
        with mock.patch.object(sys, "platform", platform):
            return "\n".join(local_ca.trust_directions())

    def test_per_platform(self):
        crt = shlex.quote(os.path.join(store.data_dir(), "local-ca.crt"))
        mac, linux, win = self.directions("darwin"), self.directions("linux"), self.directions("win32")
        self.assertIn("sync-roms config ca", mac)
        self.assertIn(f"security add-trusted-cert -r trustRoot -p ssl -k ~/Library/Keychains/login.keychain-db {crt}", mac)
        self.assertIn(f"sudo trust anchor --store {crt}", linux)
        self.assertIn("update-ca-certificates", linux)
        self.assertIn("certutil -d sql:$HOME/.pki/nssdb", linux)
        self.assertIn(f"certutil -user -addstore Root {crt}", win)
        for text in (mac, linux, win):
            self.assertIn("Firefox", text)
            self.assertIn("other devices", text)
        self.assertNotIn("security add-trusted-cert", linux)

    def test_quotes_a_path_with_spaces(self):
        with mock.patch.object(local_ca, "_paths", return_value=("/a b/local-ca.crt", "/a b/k")):
            with mock.patch.object(sys, "platform", "win32"):
                self.assertIn("addstore Root '/a b/local-ca.crt'", "\n".join(local_ca.trust_directions()))

    def test_made_ca_hint_includes_them(self):
        with mock.patch.object(sys, "platform", "linux"):
            hint = local_ca.made_ca_hint()
        self.assertIn("Made the local CA", hint)
        self.assertIn(os.path.join(store.data_dir(), "local-ca.crt"), hint)
        self.assertIn("sudo trust anchor --store", hint)


class Commands(helpers.Cmd):
    def setUp(self):
        super().setUp()
        store.write_cards({"Nova": {"layout": "esde"}})
        self.enterContext(mock.patch.object(sys, "platform", "linux"))  # never the real `security`
        self.enterContext(mock.patch.object(subprocess, "run", side_effect=AssertionError("real subprocess")))

    def test_ca_creates_once(self):
        code, out, _ = self.run_cmd("config", "ca")
        self.assertEqual(code, 0)
        self.assertIn("Made the local CA", out)
        self.assertIn(self.path("local-ca.crt"), out)
        with open(self.path("local-ca.crt"), "rb") as f:
            first = f.read()
        code, out, _ = self.run_cmd("config", "ca")
        self.assertEqual(code, 0)
        self.assertNotIn("Made the local CA", out)
        self.assertIn("Local CA:", out)
        self.assertRegex(out, r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}")
        with open(self.path("local-ca.crt"), "rb") as f:
            self.assertEqual(f.read(), first)

    def test_ca_takes_no_arguments(self):
        self.assertEqual(self.run_cmd("config", "ca", "x")[0], 2)

    def test_ca_offers_trust_on_mac(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 1 if argv[1] == "verify-cert" else 0, b"", b"")
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(ui, "has_terminal", return_value=True), \
                mock.patch.object(subprocess, "run", run), mock.patch.object(ui, "confirm", return_value=True):
            code, out, _ = self.run_cmd("config", "ca")
        self.assertEqual(code, 0)
        self.assertEqual([c[1] for c in calls], ["verify-cert", "add-trusted-cert"])
        self.assertIn("trustRoot", calls[1])
        self.assertEqual(calls[1][-1], self.path("local-ca.crt"))

    def test_ca_already_trusted_or_declined(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(ui, "has_terminal", return_value=True), \
                mock.patch.object(subprocess, "run", run):
            code, out, _ = self.run_cmd("config", "ca")
        self.assertEqual([c[1] for c in calls], ["verify-cert"])
        self.assertIn("trusted", out)

    def test_ca_declined_shows_command(self):
        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 1, b"", b"")
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(ui, "has_terminal", return_value=True), \
                mock.patch.object(subprocess, "run", run), mock.patch.object(ui, "confirm", return_value=False):
            code, out, _ = self.run_cmd("config", "ca")
        self.assertIn("security add-trusted-cert", out)
        self.assertIn("Firefox", out)
        self.assertIn("other devices", out)

    def test_ca_elsewhere_prints_how(self):
        with mock.patch.object(sys, "platform", "linux"), mock.patch.object(subprocess, "run") as run:
            code, out, _ = self.run_cmd("config", "ca")
        run.assert_not_called()
        self.assertIn("sudo trust anchor --store", out)
        self.assertIn("Firefox", out)

    def test_cert_creates_once(self):
        code, out, _ = self.run_cmd("config", "cert", "Nova")
        self.assertEqual(code, 0)
        self.assertIn("Made a certificate for nova.local", out)
        self.assertIn("Made the local CA", out)
        self.assertIn("sudo trust anchor --store", out)
        code, out, _ = self.run_cmd("config", "cert", "Nova")
        self.assertIn("Certificate for nova.local", out)
        self.assertRegex(out, r"valid until \d{4}-\d\d-\d\d")
        self.assertNotIn("Made the local CA", out)

    def test_ca_half_or_damaged_fails(self):
        local_ca.ensure_ca()
        with open(self.path(local_ca.CA_CERT), "w") as f:
            f.write("garbage")
        code, _, err = self.run_cmd("config", "ca")
        self.assertEqual(code, 1)
        self.assertIn("local-ca.crt", err)
        code, _, err = self.run_cmd("config", "cert", "Nova")
        self.assertEqual(code, 1)
        self.assertIn("move both away", err)
        os.remove(self.path(local_ca.CA_CERT))
        code, _, err = self.run_cmd("config", "ca")
        self.assertEqual(code, 1)
        self.assertIn("Only one of", err)

    def test_cert_with_no_host_warns(self):
        store.write_cards({"日本": {"layout": "spruce"}})
        with mock.patch.object(local_ca, "_NO_HOST", set()):
            code, _, err = self.run_cmd("config", "cert", "日本")
        self.assertEqual(code, 1)
        self.assertIn("no letter or digit", err)
        self.assertFalse(os.path.exists(self.path(local_ca.CA_CERT)))

    def test_cert_usage(self):
        for argv in (("config", "cert"), ("config", "cert", "a", "b"), ("config", "cert", "Nope")):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_cmd(*argv)[0], 2)

class Certs(helpers.Cmd):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.object(subprocess, "run", side_effect=AssertionError("real subprocess")))

    def snapshot(self):
        return sorted((d, tuple(sorted(f))) for d, _, f in os.walk(store.data_dir()))

    def make_aged(self, host, days_ago):
        past = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days_ago)
        with mock.patch.object(local_ca, "_now", return_value=past):
            local_ca.ensure_device_cert(host)

    def test_lists_ca_and_certificates_and_changes_nothing(self):
        local_ca.ensure_device_cert("fresh")
        self.make_aged("old", local_ca.CERT_DAYS - 10)
        before = self.snapshot()
        code, out, _ = self.run_cmd("config", "certs")
        self.assertEqual(code, 0)
        self.assertEqual(self.snapshot(), before)
        lines = out.splitlines()
        self.assertTrue(any(l.startswith("local CA") and "in 3" in l for l in lines), out)
        fresh = next(l for l in lines if "fresh.local" in l)
        old = next(l for l in lines if "old.local" in l)
        self.assertRegex(fresh, r"\d{4}-\d\d-\d\d")
        self.assertRegex(old, r"\d{4}-\d\d-\d\d")
        self.assertNotIn("due for renewal", fresh)
        self.assertIn("due for renewal", old)

    def test_expired_certificate(self):
        self.make_aged("gone", local_ca.CERT_DAYS + 5)
        code, out, _ = self.run_cmd("config", "certs")
        self.assertEqual(code, 0)
        row = next(l for l in out.splitlines() if "gone.local" in l)
        self.assertIn("expired 5 days ago", row)
        self.assertNotIn("due for renewal", row)

    def test_other_ca(self):
        local_ca.ensure_device_cert("nova")
        for name in (local_ca.CA_CERT, local_ca.CA_KEY):
            os.remove(self.path(name))
        local_ca.ensure_ca()
        code, out, _ = self.run_cmd("config", "certs")
        self.assertEqual(code, 0)
        self.assertIn("not signed by the local CA", next(l for l in out.splitlines() if "nova.local" in l))

    def test_damaged_certificate(self):
        local_ca.ensure_device_cert("nova")
        with open(local_ca.cert_paths("nova")[0], "w") as f:
            f.write("garbage")
        code, out, _ = self.run_cmd("config", "certs")
        self.assertEqual(code, 0)
        self.assertIn("can't be read", next(l for l in out.splitlines() if "nova.local" in l))

    def test_half_a_ca_warns(self):
        local_ca.ensure_ca()
        os.remove(self.path(local_ca.CA_KEY))
        code, out, err = self.run_cmd("config", "certs")
        self.assertEqual(code, 0)
        self.assertIn("Only one of", out + err)
        self.assertNotIn("No local CA yet", out)

    def test_damaged_ca_warns_and_lists_certificates(self):
        local_ca.ensure_device_cert("nova")
        with open(self.path(local_ca.CA_CERT), "w") as f:
            f.write("garbage")
        code, out, err = self.run_cmd("config", "certs")
        self.assertEqual(code, 0)
        self.assertIn("can't be read", err + out)
        self.assertIn("not signed by the local CA", next(l for l in out.splitlines() if "nova.local" in l))

    def test_one_day_is_singular(self):
        self.make_aged("gone", local_ca.CERT_DAYS + 1)
        self.assertIn("expired 1 day ago", self.run_cmd("config", "certs")[1])

    def test_nothing_yet(self):
        code, out, _ = self.run_cmd("config", "certs")
        self.assertEqual(code, 0)
        self.assertIn("No local CA yet", out)
        self.assertIn("No device certificates yet", out)
        self.assertFalse(os.path.exists(self.path("local-ca.crt")))

    def test_takes_no_arguments(self):
        self.assertEqual(self.run_cmd("config", "certs", "extra")[0], 2)


if __name__ == "__main__":
    unittest.main()

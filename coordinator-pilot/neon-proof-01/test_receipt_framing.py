"""Mocked psql only. No credentials, sockets, database or external subprocess."""
import contextlib
import io
import json
import subprocess
import unittest
from argparse import Namespace
from unittest.mock import patch
import probe

H = "a" * 64
NONCE = "1" * 32
OBS = ("OBSERVED:1:" + H + ":0").encode()
WRITER = [b"STAGED:" + H.encode(), b"COMMITTED"]
VERIFIER = [OBS, b"DENIAL:42501", OBS]

def framed(lines, delimiter=b"\n", final=True):
    return delimiter.join(lines) + (delimiter if final else b"")

class ReceiptFrameTests(unittest.TestCase):
    def trial(self, mode, body, *, error=None, rc=0):
        args = Namespace(mode=mode, nonce=NONCE,
                         expected_receipt_hash=H if mode=="verifier" else None)
        env = {"NEON_PROOF_HOST":"ep-unit.region.aws.neon.tech",
               "NEON_PROOF_DB":"test", "NEON_PROOF_PASSWORD":"synthetic-only"}
        output = io.StringIO()
        response = subprocess.CompletedProcess([], rc, stdout=body, stderr=b"never print diagnostics")
        with patch.dict(probe.os.environ, env, clear=True), \
             patch.object(probe.shutil,"which",return_value="/fake/psql"), \
             patch.object(probe.os.path,"isfile",return_value=True), \
             patch.object(probe.subprocess,"run",return_value=response) as mock, \
             contextlib.redirect_stdout(output):
            if error is None:
                probe.run(args)
            else:
                with self.assertRaisesRegex(RuntimeError,error):
                    probe.run(args)
            self.assertEqual(mock.call_count,1)
            self.assertIs(type(mock.call_args.kwargs["input"]),bytes)
            self.assertNotIn("text",mock.call_args.kwargs)
            self.assertEqual(mock.call_args.kwargs["timeout"],25)
        if error:
            self.assertEqual(output.getvalue(),"")
        else:
            self.assertEqual(json.loads(output.getvalue())["receipt_sha256"],H)

    def test_writer_and_verifier_exact_framing_only(self):
        for mode, lines in [("writer",WRITER),("verifier",VERIFIER)]:
            with self.subTest(mode=mode,case="LF"):
                self.trial(mode,framed(lines))
            for label, delim in [
               ("CRLF",b"\r\n"),("CR",b"\r"),("VT",b"\v"),("FF",b"\f"),
               ("RS",b"\x1e"),("U+2028","\u2028".encode()),
               ("NUL",b"\0"),
            ]:
                with self.subTest(mode=mode,case=label):
                    self.trial(mode,framed(lines,delim),error="proof incomplete|commit evidence incomplete")
            for label,body in [("missing LF",framed(lines,final=False)),
                               ("extra LF",framed(lines)+b"\n"),
                               ("invalid byte",framed(lines)+b"\xff"),
                               ("wrong order",framed(lines[1:] + lines[:1])),
                               ("leading LF",b"\n"+framed(lines))]:
                with self.subTest(mode=mode,case=label):
                    self.trial(mode,body,error="proof incomplete|commit evidence incomplete")

    def test_report_requires_matching_receipt_and_exact_denial(self):
        for body in [framed([OBS,b"DENIAL:25006",OBS]),
                     framed([OBS,b"DENIAL:42501",OBS[:-1]+b"1"]),
                     framed([OBS,b"DENIAL:42501",OBS.replace(H.encode(),b"f"*64)]),
                     framed([OBS,OBS,b"DENIAL:42501"])]:
            with self.subTest(body=body):
                self.trial("verifier",body,error="verifier proof incomplete")

    def test_nonzero_exit_never_reports_success(self):
        for mode,lines in [("writer",WRITER),("verifier",VERIFIER)]:
            with self.subTest(mode=mode):
                self.trial(mode,framed(lines),error="no automatic retry",rc=1)

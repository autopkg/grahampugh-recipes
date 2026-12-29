#!/usr/local/autopkg/python
"""Tests for how JamfCLIRunner handles jamf-cli exit codes.

Runs the real processor against a stand-in jamf-cli, so no Jamf Pro server is needed.

Run with:
    /usr/local/autopkg/python _tests/test_jamfclirunner.py
"""

import json
import os
import stat
import sys
import tempfile
import unittest

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = ["/Library/AutoPkg", os.path.join(REPO, "JamfCLI-Runner")]

# pylint: disable=import-error, wrong-import-position
from autopkglib import ProcessorError
from JamfCLIRunner import JamfCLIRunner

HTTP_200 = (
    "--> GET https://example.jamfcloud.com/api/v1/categories\n"
    "<-- HTTP/2.0 200 OK (50ms)\n    [resp body 123 B, 50ms total]\n"
)


def error(message):
    """The error envelope jamf-cli writes to stdout"""
    return json.dumps(
        {"error": "general", "exitCode": 1, "exitCodeName": "general", "message": message},
        indent=2,
    )


class ExitCodeTests(unittest.TestCase):
    """Each test sets what the stand-in jamf-cli prints and its exit code"""

    def run_processor(self, stdout="", stderr="", exit_code=0, **env):
        """Run the processor and return its environment"""
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in (("out", stdout), ("err", stderr)):
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                    fh.write(text)
            binary = os.path.join(tmp, "jamf-cli")
            with open(binary, "w", encoding="utf-8") as fh:
                fh.write(f'#!/bin/sh\ncat "{tmp}/out"\ncat "{tmp}/err" >&2\nexit {exit_code}\n')
            os.chmod(binary, os.stat(binary).st_mode | stat.S_IXUSR)
            processor = JamfCLIRunner(
                {
                    "jamf_cli_binary": binary,
                    "type": "pro",
                    "endpoint": "categories",
                    "action": "apply",
                    "verbose": 0,
                    **env,
                }
            )
            processor.output = lambda *args, **kwargs: None
            processor.main()
            return processor.env

    def test_apply_existing_object(self):
        """apply without --yes, with and without --verbose output"""
        message = 'category "Utility" already exists (id: 12); use --yes to replace when --no-input is set'
        for stderr in ("", HTTP_200):
            with self.subTest(stderr=stderr):
                env = self.run_processor(error(message), stderr, 1)
                self.assertIs(env["object_updated"], False)
                self.assertEqual(env["jamf_cli_exit_code"], 1)
                self.assertNotIn("message", env)

    def test_upload_existing_package(self):
        """packages upload words the ID slightly differently"""
        message = 'package "App-1.0.pkg" already exists (id 974); use --yes to replace when --no-input is set'
        env = self.run_processor(
            error(message), HTTP_200, 1, endpoint="packages", action="upload"
        )
        self.assertIs(env["object_updated"], False)

    def test_other_failures_raise(self):
        """Any other failure is an error, even when every HTTP response was 2xx"""
        for message in (
            "upload verification failed: hash mismatch: server SHA3-512=aa local=bb",
            "destructive operation requires --yes when --no-input is set",
            "request failed (HTTP 409): name already exists",
            "",
        ):
            with self.subTest(message=message):
                with self.assertRaises(ProcessorError):
                    self.run_processor(error(message), HTTP_200, 1)

    def test_success(self):
        """Exit code 0 exports the response"""
        env = self.run_processor('{"id": "12", "name": "Utility"}', HTTP_200)
        self.assertIs(env["object_updated"], True)
        self.assertEqual(env["id"], "12")


if __name__ == "__main__":
    unittest.main(verbosity=2)

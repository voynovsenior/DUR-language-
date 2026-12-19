import unittest

import platform214


class CToolchainTests(unittest.TestCase):
    def test_linux_x64(self):
        self.assertEqual(platform214.c_toolchain("Linux", "x86_64"), (["cc"], None))

    def test_apple_commands_use_current_architecture(self):
        for machine, arch in (("x86_64", "x86_64"), ("arm64", "arm64"), ("aarch64", "arm64")):
            with self.subTest(machine=machine):
                self.assertEqual(platform214.c_toolchain("Darwin", machine),
                                 (["xcrun", "--sdk", "macosx", "clang", "-arch", arch], arch))

    def test_unsupported_hosts_fail_closed(self):
        for host in (("Linux", "aarch64"), ("Windows", "AMD64"), ("Darwin", "mips")):
            with self.subTest(host=host), self.assertRaises(ValueError):
                platform214.c_toolchain(*host)


if __name__ == "__main__":
    unittest.main()

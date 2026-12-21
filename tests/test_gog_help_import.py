"""Keep the GOG size scan and extraction aligned for original Help pages."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class GogHelpImportTests(unittest.TestCase):
    def test_help_directory_is_scanned_and_extracted(self):
        inspector = (ROOT / 'android/gog/inspect.cpp').read_text(encoding='utf-8')
        needed = inspector.split('static bool needed(', 1)[1].split('static int inspect(', 1)[0]
        scanned = set(re.findall(r'directory == "([^"]+)"', needed))
        installer = (ROOT / 'android/app/src/org/stronghold/port/GogInstaller.java').read_text(encoding='utf-8')
        directories = re.search(r'for \(String directory : new String\[\]\{([^}]+)\}', installer).group(1)
        extracted = {name.lower() for name in re.findall(r'"([^"]+)"', directories)}
        self.assertIn('help', scanned)
        self.assertIn('help', extracted)
        self.assertEqual(scanned, extracted)
        self.assertIn('command.add("--include"); command.add("/" + directory);', installer)


if __name__ == '__main__':
    unittest.main()

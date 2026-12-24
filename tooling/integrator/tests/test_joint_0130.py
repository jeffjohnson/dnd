"""The ordinary transaction must reject DEC-2026-0130 before touching disk."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from adnd1e_integrator.integrate import integrate, IntegrationError


class JointGuard(unittest.TestCase):
    def test_generic_dispatch_refuses_both_lineages_before_loading(self):
        def bundle(kind):
            gid = f"GUP-MIG-DEC-2026-0130-{kind}-r02"
            return SimpleNamespace(bundle_id=f"APPROVED-{gid}-r01", gup_id=gid, manifest={})

        csv, direct = bundle("CSV"), bundle("DEL")
        for items in ([csv], [direct], [csv, direct], [direct, csv]):
            for dry in (False, True):
                with self.subTest(items=items, dry=dry), TemporaryDirectory() as tmp:
                    with self.assertRaisesRegex(IntegrationError, "bounded joint runner"):
                        integrate(Path(tmp), "shadowdark", items, dry_run=dry)
                    self.assertEqual(list(Path(tmp).iterdir()), [])

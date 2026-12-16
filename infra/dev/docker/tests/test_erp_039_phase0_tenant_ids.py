"""ERP-039: the Phase 0 proof runner provisions its sites only with tenant ids the one rule accepts."""

from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

DOCKER_DIR = Path(__file__).resolve().parents[1]
for path in (DOCKER_DIR, DOCKER_DIR.parents[2] / "scripts"):
    if str(path) not in sys.path:
        sys.path.append(str(path))

import run_phase0_proofs  # noqa: E402
from provision_tenant_site import _TENANT_ID_RULE  # noqa: E402


class TestPhase0TenantIds(unittest.TestCase):
    def test_provisioned_tenant_ids_pass_the_tenant_id_rule(self):
        done = subprocess.CompletedProcess([], 0, stdout="{}", stderr="")
        with mock.patch.object(run_phase0_proofs, "compose_exec", return_value=done), \
                mock.patch.object(run_phase0_proofs, "_sync_components_to_container"), \
                mock.patch.object(run_phase0_proofs, "_provision_ephemeral_site") as provision:
            run_phase0_proofs.run_live_suite(project="valid-proj")
        tenant_ids = [call.args[3] for call in provision.call_args_list]
        self.assertEqual(len(set(tenant_ids)), 2, tenant_ids)
        for tenant_id in tenant_ids:
            self.assertTrue(_TENANT_ID_RULE.is_valid_tenant_id(tenant_id), tenant_id)


if __name__ == "__main__":
    unittest.main()

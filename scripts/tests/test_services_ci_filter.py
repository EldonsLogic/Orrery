"""Execute the real INF-003 workflow filter with controlled Git failures/diffs."""
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
KEYS = {'blueprint', 'control_plane', 'datasets', 'discovery', 'gateway',
        'operate', 'studio', 'engine', 'evals', 'scripts', 'infra', 'components', 'brand'}


def filter_script():
    """Extract the shell verbatim, without requiring a YAML package in CI."""
    workflow = (ROOT / '.github/workflows/tests.yml').read_text()
    block = workflow.split('        run: |\n', 1)[1].split('\n      # ---', 1)[0]
    return '\n'.join(line[10:] for line in block.splitlines())


# Not parts of python-tests: the check itself, a required check of its own, and the staging job that is switched off.
OUTSIDE = {'python-tests', 'erp-026-mariadb', 'deploy-staging'}


def jobs():
    """Each job of the workflow by its key, as text (no YAML package in CI)."""
    text = (ROOT / '.github/workflows/tests.yml').read_text(encoding='utf-8').split('\njobs:\n', 1)[1]
    found = re.split(r'(?m)^  ([\w-]+):\n', text)
    return dict(zip(found[1::2], found[2::2], strict=True))


def head(job):
    """What a job says about itself, before its steps."""
    return dict(line.strip().split(': ', 1) for line in job.split('\n    steps:\n', 1)[0].splitlines() if re.match(r' {4}[\w-]+: ', line))


def run_step(job, name, **env):
    """Run the shell of one step as it stands in the workflow, and give its exit code and what it handed on."""
    step = re.split(r'(?m)^      - ', job.split(f'      - name: {name}\n', 1)[1])[0]
    lines = re.match(r'(?: {10}.*\n|\n)+', step.split('        run: |\n', 1)[1])[0].splitlines()
    with tempfile.TemporaryDirectory() as temp:
        output = Path(temp, 'output')
        output.touch()
        # GitHub's own call for a step without "shell:"
        result = subprocess.run(['bash', '-e', '-c', '\n'.join(line[10:] for line in lines)], text=True, capture_output=True,
                                env={**os.environ, **env, 'GITHUB_OUTPUT': str(output)})
        return result.returncode, output.read_text()


class ServiceFilterTests(unittest.TestCase):
    """Assert suite selections rather than matching shell implementation text."""

    def select(self, changed, failure='', event='pull_request'):
        """Run the checked-in shell against a stub git executable."""
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / 'changes').write_text(changed)
            git = directory / 'git'
            git.write_text('#!/bin/bash\n'
                           'if [ "$1" = "$FAIL_COMMAND" ]; then exit 128; fi\n'
                           'if [ "$1" = merge-base ]; then echo base; '
                           'else cat "$CHANGES_FILE"; fi\n')
            git.chmod(0o755)
            output = directory / 'output'
            result = subprocess.run(['bash', '-c', filter_script()], text=True,
                capture_output=True, cwd=ROOT, env={**os.environ, 'PATH': f'{directory}:' + os.environ['PATH'],
                'FAIL_COMMAND': failure, 'CHANGES_FILE': str(directory / 'changes'),
                'EVENT_NAME': event, 'BASE_SHA': 'base', 'HEAD_SHA': 'head',
                'GITHUB_OUTPUT': str(output)})
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return dict(line.split('=', 1) for line in output.read_text().splitlines())

    def test_git_failures_and_empty_diffs_select_every_suite(self):
        for failure in ('merge-base', 'diff', ''):
            with self.subTest(failure=failure):
                self.assertEqual(self.select('', failure), dict.fromkeys(KEYS, 'true'))

    def test_main_and_manual_runs_select_every_suite(self):
        for event in ('push', 'workflow_dispatch'):
            self.assertEqual(self.select('', event=event), dict.fromkeys(KEYS, 'true'))

    def test_shared_scripts_select_every_suite(self):
        self.assertEqual(self.select('scripts/check_contracts.py\n'), dict.fromkeys(KEYS, 'true'))

    def test_large_diff_preserves_dependency_selection(self):
        changed = ''.join(f'services/blueprint/file_{i}.py\n' for i in range(20000))
        selected = self.select(changed)
        for name in ('blueprint', 'gateway', 'engine', 'discovery', 'operate', 'studio', 'evals'):
            with self.subTest(name=name):
                self.assertEqual(selected[name], 'true')

    def test_unknown_service_selects_every_suite(self):
        self.assertEqual(self.select('services/new_service/handler.py\n'),
                         dict.fromkeys(KEYS, 'true'))

    def test_gateway_only_change_stays_scoped(self):
        selected = self.select('services/gateway/metering.py\n')
        self.assertEqual(selected['gateway'], 'true')
        self.assertEqual(selected['blueprint'], 'false')

    def test_unmapped_test_cannot_silently_skip(self):
        """A test with no command is refused; one that was moved or deleted has nothing left to run (INF-006)."""
        wired, moved, wiring = 'apps/engine/tests/test_wired.py', 'apps/engine/tests/test_moved.py', '.github/workflows/tests.yml'
        cases = (('new test, not wired', {'infra/new_suite/tests/test_new.py': 'NEW = 1\n'}, 1),
                 ('moved, wiring follows', {wired: None, moved: 'OLD = 1\n' * 20, wiring: f'run: {moved}\n'}, 0),
                 ('moved, wiring forgotten', {wired: None, moved: 'OLD = 1\n' * 20}, 1),
                 ('deleted with its command', {wired: None, wiring: 'run: true\n'}, 0),
                 ('link to nothing, not wired', {'infra/new_suite/tests/test_link.py': Path('nowhere')}, 1))
        for name, change, code in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as temp:
                def commit(files):
                    for path, text in files.items():
                        file = Path(temp, path)
                        file.parent.mkdir(parents=True, exist_ok=True)
                        if text is None:
                            file.unlink()
                        elif isinstance(text, Path):
                            file.symlink_to(text)
                        else:
                            file.write_text(text)
                    for args in (['init', '-q'], ['add', '-A'], ['commit', '-q', '-m', 'x']):
                        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args], cwd=temp, check=True)
                    return subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=temp, text=True, capture_output=True, check=True).stdout.strip()
                base = commit({wired: 'OLD = 1\n' * 20, wiring: f'run: {wired}\n'})
                result = subprocess.run(['bash', '-c', filter_script()], cwd=temp, text=True, capture_output=True,
                    env={**os.environ, 'EVENT_NAME': 'pull_request', 'BASE_SHA': base, 'HEAD_SHA': commit(change),
                         'GITHUB_OUTPUT': str(Path(temp, 'output'))})
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertEqual('Unmapped test' in result.stdout, bool(code))

    def test_shared_contracts_and_cross_service_dependencies(self):
        """A dependency edit must exercise each downstream consumer."""
        self.assertEqual(self.select('contracts/event.schema.json\n'),
                         dict.fromkeys(KEYS, 'true'))
        for path, consumers in (
            ('services/blueprint/events/evstream.py', ('gateway', 'operate', 'engine', 'discovery', 'studio', 'evals')),
            ('services/datasets/generator.py', ('studio',)),
            ('web/app/messages/ar.json', ('studio',)),
            ('web/app/vercel.json', ('studio',)),
            ('web/app/src/samples/documents.json', ('studio',)),
            ('web/app/src/practice-tools/answers.fixture.json', ('studio',)),
            ('apps/engine/change_engine/change_engine/print_formats/invoice.py', ('studio', 'engine')),
            ('connectors/messaging/send.py', ('studio',)),
            ('services/control-plane/flags.py', ('studio', 'control_plane')),
            ('services/control-plane/identity.py', ('operate',)),
            ('services/discovery/templates/trading-distribution/blueprint.template.json', ('operate',)),
            ('components/core/trading_ar/pack.py', ('studio', 'engine')),
        ):
            selected = self.select(path + '\n')
            for consumer in consumers:
                with self.subTest(path=path, consumer=consumer):
                    self.assertEqual(selected[consumer], 'true')

    def test_a_push_to_main_starts_for_every_web_file_the_studio_compares_with(self):
        """The list of paths leaves the web folder out, so each of these files has to be named after it (WEB-062)."""
        paths = re.findall(r'^      - "(.+)"$', (ROOT / '.github/workflows/tests.yml').read_text(encoding='utf-8'), re.M)
        named = [p for p in paths[paths.index('!web/**') + 1:] if not p.startswith('!')]
        kinds = {'**/': '(?:.*/)?', '**': '.*', '*': '[^/]*'}
        rules = [re.compile(re.sub(r'\*\*/|\*\*|\*|[^*]+', lambda m: kinds.get(m[0]) or re.escape(m[0]), p)) for p in named]
        for path in ('web/app/demo-pages.json', 'web/app/vercel.json', 'web/app/messages/ar.json', 'web/app/src/samples/documents.json',
                     'web/app/src/practice-tools/answers.fixture.json', 'web/app/public/fonts/a.woff2', 'web/app/src/styles/fonts.css'):
            with self.subTest(path=path):
                self.assertEqual(self.select(path + '\n')['studio'], 'true')
                self.assertTrue(any(r.fullmatch(path) for r in rules))

    def test_new_main_suites_are_mapped_and_selected(self):
        """Merged security and contrast tests must reach their configured suites."""
        paths = (
            ('services/blueprint/tests/factory/test_analysis.py', 'blueprint'),
            ('services/blueprint/tests/factory/test_analysis_evasions.py', 'blueprint'),
            ('apps/engine/change_engine/change_engine/tests/test_caller_roles.py', 'engine'),
            ('apps/engine/change_engine/change_engine/tests/test_ce_sec_003_security.py', 'engine'),
            ('apps/engine/change_engine/change_engine/tests/test_ce_sec_003_policy_persistence.py', 'engine'),
            ('apps/engine/change_engine/change_engine/tests/test_api_deployment.py', 'engine'),
            ('docs/brand/tools/test_tenant_contrast.py', 'brand'),
        )
        for path, suite in paths:
            with self.subTest(path=path):
                self.assertEqual(self.select(path + '\n')[suite], 'true')

    def test_what_the_demo_examples_are_made_from_selects_studio(self):
        """WEB-062: the studio suite compares web/app/src/samples with what this code produces."""
        for path in ('web/app/src/samples/documents.json', 'apps/engine/change_engine/change_engine/print_formats/x.py',
                     'services/control-plane/identity.py'):
            with self.subTest(path=path):
                self.assertEqual(self.select(path + '\n')['studio'], 'true')

    def test_a_change_to_only_an_example_starts_the_workflow(self):
        """On main "!web/**" leaves web out, so the examples are named after it; pull requests have no filter."""
        on_pull_request, on_push = self.triggers()
        self.assertNotIn('paths', on_pull_request)
        self.assertIn('- "!web/**"', on_push)
        self.assertGreater(on_push.find('- "web/app/src/samples/**"'), on_push.find('- "!web/**"'))

    def triggers(self):
        workflow = (ROOT / '.github/workflows/tests.yml').read_text()
        return workflow.split('\n  pull_request:', 1)[1].split('\njobs:')[0].split('\n  push:\n', 1)

    def test_every_pull_request_gets_a_result(self):
        """INF-006: a filter would leave the required check waiting for ever, and GitHub reports a skipped job as passed.
        So python-tests runs whatever happened before it, and nothing else may carry its name."""
        self.assertEqual(self.triggers()[0].strip(), '')
        found = jobs()
        self.assertEqual(head(found['python-tests'])['if'], '${{ always() }}')
        self.assertIn('        if: ${{ always() }}\n        env:\n          PARTS: ${{ toJSON(needs) }}\n        run: |\n', found['python-tests'])
        self.assertEqual(found['python-tests'].count('      - '), 1)
        self.assertEqual([key for key, job in found.items() if head(job)['name'] == 'python-tests'], ['python-tests'])

    def test_the_required_check_waits_for_every_part(self):
        """INF-006: a part that is not named there could fail, or never run, behind a green check."""
        found = jobs()
        parts = set(found) - OUTSIDE - {'pick-suites'}
        self.assertGreaterEqual(len(parts), 2)
        self.assertCountEqual(re.findall(r'[\w-]+', head(found['python-tests'])['needs']), parts | {'pick-suites'})
        self.assertNotIn('needs', head(found['pick-suites']))
        for key in parts:
            self.assertEqual(head(found[key])['needs'], 'pick-suites', key)
            self.assertLessEqual(int(head(found[key])['timeout-minutes']), 40, f'{key}: split a slow part, do not give it more time')
        for key in parts | {'pick-suites'}:
            self.assertNotIn('if', head(found[key]), key)
        self.assertNotIn('continue-on-error', ''.join(found.values()))
        # one spelling of the key only, so that every check here for a condition sees it
        self.assertNotRegex(''.join(found.values()), r'''["']if["'] *:|\bif +:''')

    def test_the_required_check_passes_only_when_every_part_has_passed(self):
        job, passed = jobs()['python-tests'], {'result': 'success', 'outputs': {}}
        def code(**parts):
            return run_step(job, 'Every part has passed', PARTS=json.dumps(parts))[0]
        self.assertEqual(code(a=passed, b=passed), 0)
        for result in ('failure', 'cancelled', 'skipped', '', None):
            with self.subTest(result=result):
                self.assertNotEqual(code(a=passed, b={'result': result, 'outputs': {}}, c=passed), 0)
        self.assertNotEqual(code(), 0)
        self.assertNotEqual(run_step(job, 'Every part has passed', PARTS='')[0], 0)

    def test_every_part_takes_over_the_whole_choice_or_fails(self):
        """INF-006: a suite whose choice got lost on the way would be left out of a part that still passes."""
        found, choice = jobs(), dict.fromkeys(KEYS, 'false') | {'studio': 'true'}
        self.assertIn('\n    outputs:\n      suites: ${{ toJSON(steps.filter.outputs) }}\n    steps:\n', '\n' + found['pick-suites'])
        self.assertEqual(found['pick-suites'].count('\n        id: filter\n'), 1)
        used = set()
        for key in set(found) - OUTSIDE - {'pick-suites'}:
            with self.subTest(part=key):
                name = 'Take over the choice of suites (fail-closed)'
                before, step = found[key].split(f'      - name: {name}\n')
                self.assertTrue(step.startswith('        id: filter\n        env:\n          SUITES: ${{ needs.pick-suites.outputs.suites }}\n'))
                self.assertNotIn('steps.filter', before)
                # with a condition on it this step could be skipped, and every suite of the part with it
                self.assertNotRegex(before + re.split(r'(?m)^      - ', step)[0], r'(?m)^ +(- )?if:')
                code, handed_on = run_step(found[key], name, SUITES=json.dumps(choice))
                self.assertEqual((code, dict(line.split('=', 1) for line in handed_on.splitlines())), (0, choice))
                for lost in ('', '{}', 'null', json.dumps(choice | {'studio': ''}), json.dumps(choice | {'studio': None}),
                             *(json.dumps({k: v for k, v in choice.items() if k != gone}) for gone in ('scripts', 'studio'))):
                    self.assertNotEqual(run_step(found[key], name, SUITES=lost)[0], 0, lost)
                used |= set(re.findall(r'steps\.filter\.outputs\.(\w+)', step))
        self.assertEqual(used, KEYS)

    def test_the_guard_on_role_writers_runs_every_time(self):
        """SEC-026: a store that says which roles a company defines can come from any folder, and most of them do not
        select the control-plane suite. So this one test runs without a choice, on pull requests and on main."""
        test = 'services/control-plane/tests/identity/test_sec026_no_role_store_yet.py'
        self.assertTrue((ROOT / test).is_file())
        for path in ('services/gateway/x.py', 'services/operate/x.py', 'apps/engine/x.py', 'components/x.py', 'infra/x.py'):
            self.assertEqual(self.select(path + '\n')['control_plane'], 'false', path)  # else the step is not needed
        steps = re.split(r'(?m)^      - ', jobs()['tests-services'])
        self.assertEqual([step.split('\n', 1)[1].split('\n\n')[0] for step in steps if test in step],
                         [f'        if: ${{{{ !cancelled() }}}}\n        run: python3 -m pytest --noconftest {test} -q'])
        on_push = self.triggers()[1]
        self.assertIn('- "**"', on_push)
        self.assertNotRegex(on_push, r'- "!(services|apps|connectors|components|infra|scripts)\b')

    def test_the_limit_store_check_can_be_required(self):
        """SEC-009: a path filter leaves a required check waiting for ever, and GitHub reports a skipped job as passed.
        ADR-0156 names the check, so a new name must reach it as well."""
        workflow = (ROOT / '.github/workflows/limit-store.yml').read_text()
        on_pull_request = workflow.split('\n  pull_request:', 1)[1].split('\n  push:\n', 1)[0]
        self.assertEqual(on_pull_request.strip(), '')
        job, steps = workflow.split('\n  limit-store:\n', 1)[1].split('\n    steps:\n')
        self.assertNotRegex(job, r'(?m)^    (if|needs|continue-on-error):')
        self.assertNotRegex(steps, r'(?m)^      [- ] (if|continue-on-error):')  # no step may be left out, or fail unseen
        self.assertEqual(steps.count('pytest services/operate/tests/runtime/test_valkeystore.py'), 1)
        self.assertIn('echo "REQUIRE_LIMIT_STORE=1"', steps)
        name = job.split('    name: ', 1)[1].split('\n', 1)[0]
        self.assertIn(f'`{name}`', (ROOT / 'docs/decisions/ADR-0156-valkey-for-the-shared-chat-limits.md').read_text())

    def test_code_moved_into_the_documentation_selects_its_suite(self):
        """INF-006: git reports a moved file by its new path only, unless told otherwise."""
        with tempfile.TemporaryDirectory() as temp:
            def git(*args):
                return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'diff.renames=true', *args],
                    cwd=temp, text=True, capture_output=True, check=True).stdout.strip()
            old, new = Path(temp, 'services/gateway/metering.py'), Path(temp, 'docs/metering.py')
            old.parent.mkdir(parents=True)
            new.parent.mkdir()
            old.write_text('RATE = 1\n' * 20)
            git('init', '-q')
            git('add', '-A')
            git('commit', '-q', '-m', 'one')
            base = git('rev-parse', 'HEAD')
            git('mv', str(old), str(new))
            git('commit', '-q', '-m', 'two')
            head = git('rev-parse', 'HEAD')
            for event in ('pull_request', 'push'):
                with self.subTest(event=event):
                    output = Path(temp, f'output-{event}')
                    result = subprocess.run(['bash', '-c', filter_script()], cwd=temp, text=True, capture_output=True,
                        env={**os.environ, 'EVENT_NAME': event, 'BASE_SHA': base, 'HEAD_SHA': head, 'PUSH_BEFORE': base,
                             'PUSH_AFTER': head, 'GITHUB_OUTPUT': str(output)})
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    selected = dict(line.split('=', 1) for line in output.read_text().splitlines())
                    self.assertEqual((selected['gateway'], selected['scripts']), ('true', 'false'))

    def test_a_change_without_code_selects_no_suite(self):
        """INF-006: these pull requests now start the job, and it must stay short for them."""
        for changed in ('docs/PLAN.md\n', 'README.md\nNOTICE.md\ndocs/log/x.md\n', 'web/app/src/page.tsx\nweb/pnpm-lock.yaml\n'):
            with self.subTest(changed=changed):
                self.assertEqual(self.select(changed), dict.fromkeys(KEYS, 'false'))

    def test_brand_inputs_select_contrast_suite(self):
        """Both theme implementation and token edits affect contrast results."""
        for path in ('docs/brand/tools/derive_tenant_theme.py',
                     'docs/brand/tokens/base.json'):
            with self.subTest(path=path):
                self.assertEqual(self.select(path + '\n')['brand'], 'true')

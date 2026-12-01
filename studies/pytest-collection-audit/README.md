# pytest collection audit

This opt-in plugin counts collected pytest items by relative test file. A
configurable ceiling flags files that exceed their budget. The collection
order is preserved and the report is deterministic JSON. The supplied checks
collect two synthetic fixture files without executing test bodies.

## Run the synthetic checks

Use a clean local checkout of [the recorded pytest source
revision](https://github.com/pytest-dev/pytest/commit/ead31721f3a48e0e51a9f0f7c661b77a93386e62)
with upstream tags available. The offline provisioning Python environment
must already contain setuptools-scm 10.3.4, vcs-versioning 2.6.0, iniconfig
2.3.0, packaging 26.2, pluggy 1.6.0, Pygments 2.18.0 and colorama 0.4.6.

From the study directory, supply the path to that pytest checkout:

    python -B provision.py --upstream <pinned-pytest-checkout>
    python -B finalize_version.py --upstream <pinned-pytest-checkout>
    python -B finalize_version.py --upstream <pinned-pytest-checkout> --verify
    python -I -S -B check_scenario.py baseline
    python -I -S -B check_scenario.py report
    python -I -S -B check_scenario.py repeat
    python -I -S -B check_scenario.py no-output
    python -I -S -B check_scenario.py invalid-limit
    python -I -S -B check_scenario.py invalid-text
    python -I -S -B summarize.py

The report and repeat cases enable the plugin and produce identical report
bytes. With a budget of one, the expected report is:

    {"files":[{"path":"test_a.py","count":2,"over_budget":true},{"path":"test_b.py","count":1,"over_budget":false}]}

The baseline uses pytest alone. The no-output case registers the plugin
without requesting a report. The ordinary validation cases reject a negative
and a nonnumeric ceiling. The runner verifies the staged runtime hashes
before importing pytest, disables external plugins, and supplies only the
inspected synthetic fixtures. Pytest collection imports Python files. Use
the local harness with its supplied fixtures.

## Pytest attribution

The study uses pytest's [collection-finish hook](https://github.com/pytest-dev/pytest/blob/ead31721f3a48e0e51a9f0f7c661b77a93386e62/src/_pytest/hookspec.py).
The pinned pytest dependency is credited to Holger Krekel and others. See
[pytest's original MIT notice](https://github.com/pytest-dev/pytest/blob/ead31721f3a48e0e51a9f0f7c661b77a93386e62/LICENSE)
for the terms and notice covering pytest itself.

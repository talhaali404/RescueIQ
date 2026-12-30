"""Repository-wide Jinja template compilation checks.

Rendering a subset of pages in browser tests does not guarantee that every
template can be parsed. Compile the complete Flask template set so syntax
regressions are caught before changes are merged.
"""

import app as rescueiq


def test_every_registered_jinja_template_compiles():
    template_names = rescueiq.app.jinja_env.list_templates()
    assert template_names, "Flask did not discover any templates"

    failures = {}
    for name in template_names:
        try:
            rescueiq.app.jinja_env.get_template(name)
        except Exception as exc:  # Report every broken template in one test run.
            failures[name] = f"{type(exc).__name__}: {exc}"

    assert not failures, "Jinja template compilation failures: " + repr(failures)

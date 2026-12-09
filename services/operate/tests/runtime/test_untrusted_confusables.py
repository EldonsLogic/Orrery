"""review #464 item 20: the Operate untrusted-content layer fails closed when the confusables table is missing.
Synthetic only."""
import importlib
from pathlib import Path

import pytest


def test_untrusted_import_fails_closed_with_a_con_code_when_the_confusables_table_is_missing(monkeypatch):
    from runtime import untrusted
    real = Path.read_bytes

    def read_bytes(self):
        if self.name == "confusables.txt":
            raise FileNotFoundError(self.name)
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    with pytest.raises(Exception) as e:
        importlib.reload(untrusted)  # re-runs the load of sanitise and confusables from their files
    assert getattr(e.value, "code", None) == "CON-020"
    monkeypatch.undo()
    importlib.reload(untrusted)  # leave the module usable for the other tests
    assert untrusted.canonical({"a": 1}) == '{"a":1}'


def test_sanitise_loaded_by_path_without_an_injected_confusables_module_fails_closed():
    """QA-032: sanitise.py has no by-path loader of its own; loaded outside its package it needs the caller's
    confusables module and raises instead of looking the name up anywhere else."""
    from runtime import untrusted
    with pytest.raises(ImportError):
        untrusted._load("sanitise")
    assert untrusted._san.confusables.__name__ == "_seshna_rt_confusables"  # the injected, by-path module
    assert untrusted._san._CONF  # the full pinned table loaded

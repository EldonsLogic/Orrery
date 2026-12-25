"""AI drafts the tests and translations of an approved component (BPL-017). See README.md in this folder.

Pure functions for `factory.drafting`: `block` says what the model is told, `vet` says what may be kept of its reply, and
`problems` tells every reason `block` would refuse, for a person who is asked to approve.
Nothing here asks a model, reads the request store or writes a file. `Drafter.draft_tests` is the only way in, behind the
same gate as `Drafter.draft`."""
from .gate import block, problems
from .parse import vet

__all__ = ["block", "problems", "vet"]

# Future agent integration

Agent and terminal integration are outside the current desktop prototype. The
legacy OpenShorts CLI, its PyPI publication workflow, and hosted MCP registry
entries have been removed from the working tree; they remain available in Git
history for provenance and review.

Before adding an Omniclips integration, define its local-only transport,
authentication, supported operations, consent and credential handling, and
compatibility with the desktop supervisor. Design and test it against the
current desktop API; do not point registry metadata at an inherited hosted
service or assume old hosted credentials and account flows still exist.

The retained standalone MCP implementation references retired social posting routes. It is excluded from the managed desktop payload and is not a working publishing integration; redesign and test its tool/API contract before enabling it.

The obsolete hosted ChatGPT agent registry has also been removed; its history remains in Git. Do not restore its inherited hosted endpoint.

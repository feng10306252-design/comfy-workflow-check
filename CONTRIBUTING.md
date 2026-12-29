# Contributing

Bug reports and improvements are welcome. This is a new independent preflight tool. Please include the tool version, operating system, relevant ComfyUI version, a diagnostic code, and a minimal synthetic JSON reproduction. Do not upload private workflows, original prompts, credentials, model files, proprietary assets, or raw object_info dumps.

For changes:

1. Add a small synthetic regression test that fails before your fix.
2. Preserve read-only behavior and keep runtime dependencies in the Python standard library.
3. Run `python -m unittest discover -s tests -v`.
4. For H3 rules, link the public documentation or upstream source defining the behavior and distinguish static facts from runtime assumptions.
5. Update both README files when commands or supported behavior change.

Priorities for future work: topology-aware runtime uncertainty, explicit reference-slot mappings, selective diagnostics for inactive branches, a wider matrix of small exported subgraphs, and optional language-localized diagnostics. These are planned directions, not implemented features.

# Security and privacy

The tool is designed to process JSON as data, not executable code. It makes no network requests and does not read assets referenced by the input. It never executes custom node code, loads pickle/model data, or installs extensions. A workflow with no preflight findings is not thereby trusted or safe to execute.

Do not submit raw workflows, credentials, private prompts, file paths, or assets to public issues. For a vulnerability, use the repository's private vulnerability reporting feature if available; otherwise post only a sanitized description that does not reveal an exploit or private data. The current first release is 0.1.0.

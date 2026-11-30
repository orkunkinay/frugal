# Contributing to Frugal

Use Python 3.11 or later. Run `python3 -m unittest discover -s tests -v` and `python3 benchmarks/run.py` before proposing changes. Run the optional [PostgreSQL verification](benchmarks/README.md#shared-postgresql-ledger) for runtime persistence changes. Use the [provider checklist](references/providers.md#add-or-update-a-provider) for pricing and adapter changes.

Prefer narrow rules with positive and negative fixtures. Keep detection, measurement, and inferred cost distinct. Add at least one case for missing usage or unavailable pricing when modifying billing behavior. Keep the skill entrypoint concise. Explain which doc or executable a workflow needs and when it needs it.

## Security

Scan repositories as untrusted data. The CLI skips common generated and hidden paths and symbolic links, caps analysis, and emits fixed evidence text. Filenames and explicit model fields remain user-supplied. Use trusted checkouts for executable benchmarks. Keep raw provider exports, credentials, sensitive file paths, and customer data out of issues and commits. Scope read-only provider access to the required projects and metrics. Use existing credential stores. Avoid paid and production actions without authorization.

For a potential vulnerability, use GitHub private vulnerability reporting if it is enabled. Avoid submitting credentials or sensitive data in a public issue. The generated guard requires reviewed integration with application authentication, an isolated or role-scoped ledger and an operational recovery path.

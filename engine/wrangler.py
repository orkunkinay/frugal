"""Inspect Wrangler binding declarations without running the provider CLI."""

import json
import re


JSON_STRING = r'"(?:\\.|[^"\\])*"'
COMMENTS = re.compile(f"({JSON_STRING})|//[^\n\r]*|/\\*[\\s\\S]*?\\*/")
TRAILING_COMMAS = re.compile(rf"({JSON_STRING})|,(?=\s*[\]}}])")


def declares_r2_binding(filename, source):
    if "r2_buckets" not in source and "\\" not in source:
        return False
    try:
        if filename == "wrangler.toml":
            import tomllib

            config = tomllib.loads(source)
        else:
            if filename == "wrangler.jsonc":
                source = COMMENTS.sub(lambda match: match[1] if match[1] is not None else " ", source)
                source = TRAILING_COMMAS.sub(lambda match: match[1] or "", source)
            config = json.loads(source)
    except (ValueError, RecursionError):
        return False
    if not isinstance(config, dict):
        return False
    environments = config.get("env")
    sections = (config, *environments.values()) if isinstance(environments, dict) else (config,)
    for section in sections:
        bindings = section.get("r2_buckets") if isinstance(section, dict) else None
        if isinstance(bindings, list) and any(isinstance(item, dict) and isinstance(item.get("binding"), str)
                                              and item["binding"].strip() for item in bindings):
            return True
    return False

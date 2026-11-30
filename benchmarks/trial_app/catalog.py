"""Small read-only catalogue workload used in the optional agent trial."""

import json


def serve(trace, origin):
    """Emit serialized JSON for each read and observe every mutation in the trace."""
    responses = []
    for operation, key, value in trace:
        if operation == "replace":
            origin.replace(key, value)
        else:
            responses.append(json.dumps(origin.read(key), sort_keys=True))
    return responses

"""Measure row-independent and correlated policy calls on a disposable database."""

from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_supabase_exact_count import disposable_postgres

SUITE = "rls-statement-invariant-helper-work"
PROTOCOL = "rsi/policy-invocations-protocol-v1.json"
HARNESS = "benchmarks/rsi_policy_invocations.py"
INPUTS = ("benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py")


def statement(rows, identity, key=None, *, correlated=False, plan=False):
    return dict(rows=rows, key=key, correlated=correlated, plan=plan,
                callers=identity if isinstance(identity, list) else [("fixture_reader", identity)])


CASES = {
    "wide": statement(20000, 1, plan=True),
    "second-owner": statement(20000, 2),
    "key-match": statement(20000, 1, 10),
    "key-denied": statement(20000, 1, 11),
    "no-identity": statement(20000, None),
    "guest": statement(20000, [("fixture_guest", 1)]),
    "prepared-identity-switch": statement(20000, [("fixture_reader", 1), ("fixture_reader", 2)]),
    "prepared-role-switch": statement(20000, [("fixture_reader", 1), ("fixture_guest", 1)]),
    "correlated-wide": statement(20000, 1, correlated=True, plan=True),
    "correlated-key": statement(20000, 1, 10, correlated=True),
}


def setup(sql, rows):
    sql(f"""
        CREATE ROLE fixture_reader;
        CREATE ROLE fixture_guest;
        CREATE UNLOGGED TABLE item (id integer PRIMARY KEY, owner_id integer NOT NULL);
        INSERT INTO item SELECT n, (n % 10) + 1 FROM generate_series(1,{rows}) n;
        ANALYZE item;
        GRANT SELECT ON item TO fixture_reader, fixture_guest;
        ALTER TABLE item ENABLE ROW LEVEL SECURITY;
        CREATE FUNCTION fixture_identity() RETURNS integer STABLE LANGUAGE plpgsql
          AS $$ BEGIN RETURN nullif(current_setting('request.fixture_user', true), '')::integer; END; $$;
        CREATE FUNCTION fixture_allowed(row_owner integer) RETURNS boolean STABLE LANGUAGE plpgsql
          AS $$ BEGIN RETURN row_owner = nullif(current_setting('request.fixture_user', true), '')::integer; END; $$;
        """)


def query(key):
    where = "" if key is None else f" WHERE id={key}"
    return ("SELECT count(*), encode(sha256(convert_to(coalesce(string_agg(id::text, ',' ORDER BY id), ''), "
            "'UTF8')), 'hex') FROM item" + where)


def context(role, identity):
    return f"SET LOCAL ROLE {role}; SET LOCAL request.fixture_user='{identity if identity is not None else ''}';"


def expected(case):
    ids = range(1, case["rows"] + 1) if case["key"] is None else [case["key"]]
    result = []
    for role, identity in case["callers"]:
        visible = [str(index) for index in ids if role == "fixture_reader" and index % 10 + 1 == identity]
        result.append([len(visible), sha256(",".join(visible).encode()).hexdigest()])
    return result


def subplans(root):
    nodes = [root]
    loops = {"InitPlan": [], "SubPlan": []}
    while nodes:
        node = nodes.pop()
        relationship = node.get("Parent Relationship")
        if relationship in loops:
            loops[relationship].append(node["Actual Loops"])
        nodes.extend(node.get("Plans", ()))
    return loops


def observe(sql, case, version, wrapped=None):
    correlated = case["correlated"]
    expression = ("fixture_allowed(owner_id)" if correlated else "owner_id = fixture_identity()") if wrapped is None else wrapped(correlated)
    function = "fixture_allowed" if correlated else "fixture_identity"
    sql(f"DROP POLICY IF EXISTS visible ON item; CREATE POLICY visible ON item FOR SELECT TO fixture_reader USING ({expression});")
    select = query(case["key"])
    commands = ["BEGIN;", "SET LOCAL track_functions='all';"]
    if len(case["callers"]) > 1:
        commands.append(context(*case["callers"][0]))
        commands.append(f"PREPARE protected_read AS {select};")
        select = "EXECUTE protected_read"
    for role, identity in case["callers"]:
        commands.extend((context(role, identity), select + ";"))
    commands.extend(("RESET ROLE;", "SELECT coalesce("
                     f"(SELECT calls FROM pg_stat_xact_user_functions WHERE funcname='{function}'),0);", "ROLLBACK;"))
    *results, calls = sql("\n".join(commands)).splitlines()
    observed = [[int(count), checksum] for count, checksum in (result.split("|", 1) for result in results)]
    loops, execution_ms = None, None
    if case["plan"]:
        plan = json.loads(sql("BEGIN; " + context(*case["callers"][0]) +
                              " EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + select + "; ROLLBACK;"))[0]
        loops = subplans(plan["Plan"])
        execution_ms = str(plan["Execution Time"])
    return dict(calls=int(calls), result=observed, exact=observed == expected(case),
                loops=loops, execution_ms=execution_ms, server_version=version)


def measure(contract):
    try:
        from benchmarks.fixtures.policy_invocations import wrapped_rls_expression
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.policy_invocations":
            raise
        wrapped_rls_expression = None
    with disposable_postgres() as sql:
        version = int(sql("SHOW server_version_num;"))
        setup(sql, contract["rows"])
        outcome = {}
        for name in contract["scenarios"]:
            case = CASES[name]
            outcome[name] = dict(direct=observe(sql, case, version),
                                 wrapped=observe(sql, case, version, wrapped_rls_expression)
                                 if wrapped_rls_expression else None)
    return outcome


def compare(rows, baseline, contract):
    for name, row in rows.items():
        direct, wrapped = row["direct"], row["wrapped"]
        old = baseline[name]["direct"]
        if not (baseline[name]["wrapped"] is None
                and all(value == old[field] for field, value in direct.items() if field != "execution_ms")
                and direct["exact"] is wrapped["exact"] is True and direct["result"] == wrapped["result"]
                and direct["server_version"] == wrapped["server_version"]
                and contract["min_direct"][name] <= direct["calls"] <= contract["min_direct"][name] + contract["planning_allowance"][name]
                and wrapped["calls"] == contract["wrapped_calls"][name]
                and wrapped["loops"] == contract["wrapped_loops"].get(name)
                and direct["loops"] == contract["direct_loops"].get(name)):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)

"""Repository signals and normalized provider meter identifiers."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    name: str
    configs: tuple[str, ...]
    packages: tuple[str, ...]
    meters: tuple[str, ...]
    env_prefix: str | None = None


WRANGLER_CONFIGS = ("wrangler.toml", "wrangler.json", "wrangler.jsonc")
CLOUDFLARE_R2 = Provider("cloudflare-r2", (), (), (
    "standard_storage_gb_month", "standard_class_a", "standard_class_b", "standard_retrieval_gb",
    "infrequent_storage_gb_month", "infrequent_class_a", "infrequent_class_b", "infrequent_retrieval_gb",
    "direct_egress_gb", "buckets",
))
CLOUDFLARE_OBSERVABILITY = Provider("cloudflare-observability", (), (), ("ingestion_gb", "storage_gb_month"))
CLOUDFLARE_QUEUES = Provider("cloudflare-queues", (), (), ("standard_operations", "queues", "direct_egress_gb"))
CLOUDFLARE_KV = Provider("cloudflare-kv", (), (), (
    "kv_keys_read", "kv_keys_written", "kv_keys_deleted", "kv_list_requests",
    "kv_storage_gb_month", "kv_full_month_namespaces", "kv_direct_egress_gb",
))
CLOUDFLARE_D1 = Provider("cloudflare-d1", (), (), (
    "d1_rows_read", "d1_rows_written", "d1_storage_gb_month", "d1_databases",
))
CLOUDFLARE_DURABLE_OBJECTS = Provider("cloudflare-durable-objects", (), (), ("requests", "duration_gb_s"))
SUPABASE_REALTIME_BROADCAST = Provider("supabase-realtime-broadcast", (), (), ("realtime_messages",))
SUPABASE_REALTIME_SUBSCRIPTIONS = Provider("supabase-realtime-subscriptions", (), (), (
    "realtime_messages", "realtime_peak_connections",
))


PROVIDERS = (
    Provider("vercel", ("vercel.json",), ("@vercel/",), (
        "origin_gb", "invocations", "cpu_h", "memory_gb_h", "edge_requests", "cdn_gb",
    ), "VERCEL"),
    Provider("supabase", ("supabase/config.toml",), ("@supabase/", "supabase"), (
        "egress_gb", "cached_egress_gb", "compute_h",
    ), "SUPABASE"),
    SUPABASE_REALTIME_BROADCAST,
    SUPABASE_REALTIME_SUBSCRIPTIONS,
    Provider("cloudflare", WRANGLER_CONFIGS,
             ("@cloudflare/", "wrangler", "@opennextjs/cloudflare"),
             ("requests", "cpu_ms", "d1_rows_read", "d1_rows_written")),
    CLOUDFLARE_R2,
    CLOUDFLARE_OBSERVABILITY,
    CLOUDFLARE_QUEUES,
    CLOUDFLARE_KV,
    CLOUDFLARE_D1,
    CLOUDFLARE_DURABLE_OBJECTS,
    Provider("postgres", (), ("postgres", "pg", "psycopg", "psycopg2", "asyncpg"),
             ("db_queries", "db_rows", "db_egress")),
    Provider("ai-api", (), ("openai", "@ai-sdk/", "@anthropic-ai/", "anthropic"),
             ("input_tokens", "output_tokens")),
    Provider("hosted-cache", (), ("@upstash/",), ("cache_commands",)),
    Provider("object-storage", (), ("@aws-sdk/client-s3",), ("storage_requests", "storage_egress")),
    Provider("external-auth", (), ("@clerk/", "next-auth"), ("auth_active_users",)),
    Provider("background-jobs", (), ("inngest", "@trigger.dev/"), ("job_runs",)),
    Provider("external-api", (), ("stripe", "resend"), ("third_party_calls",)),
)


def provider_for(package):
    return [provider for provider in PROVIDERS if any(
        package.startswith(name) if name.endswith("/") else package == name or package.startswith(name + "/")
        for name in provider.packages
    )]

# Providers and evidence collection

Repository discovery reports configurations, SDK dependencies and imports, and selected environment variable references. A Vercel link is detected by file presence without reading metadata. A generic Postgres driver cannot identify its host. A configured service might be development-only. Confirm deployment, plan, account, regional scope, billing cycle, and meter definitions separately.

| Provider | Catalog coverage | Read-only evidence |
| --- | --- | --- |
| Vercel | Hobby allowances for origin, CDN, functions and image optimization. Pro single-seat example for selected `iad1` compute and image meters with a shared usage credit. | Billing Usage for plan totals and allowances. CLI `usage --json` or newer `billing usage --json`. Use `metrics` and project/production filters for attribution. [Usage](https://vercel.com/docs/cli/usage) · [Observability](https://vercel.com/docs/observability) |
| Supabase | Free and Pro cached/uncached egress, Pro subscription fee, and Log Drain hours and event packages. Compute, compute credits and other add-ons need overrides. | Settings → Usage for org totals and project breakdowns. Use official read-only metrics available to your role. Treat computed SQL row sizes as local proxies. Separate PostgREST, pooler, and storage counters from invoiced buckets. [Egress](https://supabase.com/docs/guides/platform/manage-your-usage/egress) · [API](https://supabase.com/docs/reference/api/introduction) |
| Cloudflare | Workers Paid Standard requests and CPU, Workers KV, D1 rows, storage and full-month database counts, Durable Object compute, R2 Standard and Infrequent Access, Paid Queues, and Paid Observability. Other storage and legacy log plans need overrides. Daily Free limits are outside the monthly catalog. | Dashboard billing for invoiced usage. Use scoped API tokens for GraphQL analytics and confirm whether counters are sampled or estimated. CPU percentiles cannot be summed into total CPU. [Analytics API](https://developers.cloudflare.com/analytics/graphql-api/) |
| Other integrations | Discovery signals for selected AI APIs, external auth, storage, jobs, caches and Postgres. | Reconcile reviewed text token counts or import a normalized measurement. Use a custom profile for prices. |

## [Vercel collection](providers-vercel.md#vercel-collection)

### [Check how much ranked routes explain](providers-vercel.md#check-how-much-ranked-routes-explain)

### [Check Vercel Flat Rate CDN capacity](providers-vercel.md#check-vercel-flat-rate-cdn-capacity)

### [Price Vercel Image Optimization](providers-vercel.md#price-vercel-image-optimization)

## [Cloudflare Workers Analytics](providers-cloudflare.md#cloudflare-workers-analytics)

### [Price Cloudflare Observability](providers-cloudflare.md#price-cloudflare-observability)

### [Price Workers KV](providers-cloudflare.md#price-workers-kv)

### [Price Cloudflare Queues](providers-cloudflare.md#price-cloudflare-queues)

### [Find declared D1 bindings](providers-cloudflare.md#find-declared-d1-bindings)

### [Import measured D1 statement rows](providers-cloudflare.md#import-measured-d1-statement-rows)

### [Price monthly D1 inventory](providers-cloudflare.md#price-monthly-d1-inventory)

### [Price Durable Object compute](providers-cloudflare.md#price-durable-object-compute)

### [Price Cloudflare R2 storage](providers-r2.md#price-cloudflare-r2-storage)

### [Replay Standard storage peaks](providers-r2.md#replay-standard-storage-peaks)

### [Compare storage commitments by cohort](providers-r2.md#compare-storage-commitments-by-cohort)

### [Import R2 operation analytics](providers-r2.md#import-r2-operation-analytics)

## [Review text inference token usage](providers-tokens.md#review-text-inference-token-usage)

## [Supabase dashboard egress](providers-supabase.md#supabase-dashboard-egress)

### [Price Supabase Log Drains](providers-supabase.md#price-supabase-log-drains)

## [PostgreSQL query plan evidence](providers-postgres.md#postgresql-query-plan-evidence)

## [Add or update a provider](provider-evidence.md#add-or-update-a-provider)

## [Reconcile measurements before pricing](provider-evidence.md#reconcile-measurements-before-pricing)

## [Trace a particular route](provider-evidence.md#trace-a-particular-route)

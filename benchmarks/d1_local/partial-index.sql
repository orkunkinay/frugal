CREATE INDEX listing_idx ON listings(tenant, id DESC) WHERE status = 'active'

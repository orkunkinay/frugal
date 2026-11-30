import { createClient } from '@supabase/supabase-js';
const client = createClient('unused', 'fixture');
export function list(filters) {
  return client.from('items').select('*');
}

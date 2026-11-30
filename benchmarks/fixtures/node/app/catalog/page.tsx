import { list } from '../../queries';
export default async function Page({ searchParams }) {
  const filters = await searchParams;
  return list(filters);
}

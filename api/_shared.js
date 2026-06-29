// Shared helpers for the Vercel serverless API: KV storage, auth, static data.
import { kv } from '@vercel/kv';
import DATA from './data.js';

export const MENU = DATA.menu;
export const ING = DATA.ingredients.ingredients;
export const PANTRY_SEED = DATA.pantry_seed;

// Shared-password gate. Set APP_PASSWORD in Vercel env. If unset, API is open
// (only acceptable before you configure it).
export function auth(req, res) {
  const want = process.env.APP_PASSWORD;
  if (!want) return true;
  const got = req.headers['x-mp-key'] || (req.query && req.query.k);
  if (got !== want) {
    res.status(401).json({ ok: false, error: 'unauthorized' });
    return false;
  }
  return true;
}

export async function getPantry() {
  let p = await kv.get('pantry');
  if (!p) { p = PANTRY_SEED; await kv.set('pantry', p); }
  return p;
}
export async function setPantry(p) {
  p.updated_at = new Date().toISOString();
  await kv.set('pantry', p);
  return p;
}
export async function getPlan() {
  return (await kv.get('plan')) || null;
}
export async function setPlan(p) {
  await kv.set('plan', p);
  return p;
}

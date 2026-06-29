import { auth, getPantry, setPantry } from './_shared.js';

export default async function handler(req, res) {
  if (!auth(req, res)) return;
  try {
    if (req.method === 'GET') {
      res.status(200).json(await getPantry());
      return;
    }
    if (req.method === 'POST') {
      const body = typeof req.body === 'string' ? JSON.parse(req.body) : req.body;
      const saved = await setPantry(body);
      res.status(200).json({ ok: true, updated_at: saved.updated_at });
      return;
    }
    res.status(405).json({ ok: false, error: 'method not allowed' });
  } catch (e) {
    res.status(500).json({ ok: false, error: String(e) });
  }
}

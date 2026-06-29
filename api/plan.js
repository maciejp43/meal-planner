import { auth, getPlan, setPlan } from './_shared.js';

// GET -> current plan (read by the Plan page).
// POST -> store a plan generated locally (pushed from your Claude CLI).
export default async function handler(req, res) {
  if (!auth(req, res)) return;
  try {
    if (req.method === 'GET') {
      res.status(200).json(await getPlan() || {});
      return;
    }
    if (req.method === 'POST') {
      const body = typeof req.body === 'string' ? JSON.parse(req.body) : req.body;
      await setPlan(body);
      res.status(200).json({ ok: true });
      return;
    }
    res.status(405).json({ ok: false, error: 'method not allowed' });
  } catch (e) {
    res.status(500).json({ ok: false, error: String(e) });
  }
}

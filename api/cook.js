import { auth, getPantry, setPantry, getPlan, setPlan, MENU, ING } from './_shared.js';

// Mark a plan dish cooked (or undo) and deduct/refund its ingredients from the
// shared pantry. Open-pack model: a pack drops only when fully used.
export default async function handler(req, res) {
  if (!auth(req, res)) return;
  if (req.method !== 'POST') { res.status(405).json({ ok: false, error: 'method not allowed' }); return; }
  try {
    const body = typeof req.body === 'string' ? JSON.parse(req.body) : req.body;
    const { dish_id, undo } = body;
    const dish = MENU.dishes.find(d => d.id === dish_id);
    if (!dish) { res.status(400).json({ ok: false, error: 'unknown dish' }); return; }

    const pantry = await getPantry();
    const byRef = {};
    for (const it of pantry.items) if (it.ref && !(it.ref in byRef)) byRef[it.ref] = it;
    const sign = undo ? -1 : 1;
    for (const ing of (dish.ingredients || [])) {
      const pit = byRef[ing.ref];
      const ps = pit && pit.pack_size;          // real pack size stored on the pantry item
      if (!pit || !ps) continue;
      pit.used = (pit.used || 0) + sign * ing.qty;
      if (!undo) {
        while (pit.used >= ps - 1e-9 && pit.qty > 0) { pit.qty -= 1; pit.used -= ps; }
        if (pit.qty <= 0) { pit.qty = 0; if (pit.used > 0) pit.used = 0; }
      } else {
        while (pit.used < -1e-9) { pit.qty += 1; pit.used += ps; }
        if (pit.used < 0) pit.used = 0;
      }
      pit.used = Math.round(pit.used * 100) / 100;
    }
    await setPantry(pantry);

    let plan = await getPlan();
    if (plan && plan.dishes) {
      for (const d of plan.dishes) if (d.id === dish_id) d.cooked = !undo;
      await setPlan(plan);
    }
    res.status(200).json({ ok: true, pantry, plan });
  } catch (e) {
    res.status(500).json({ ok: false, error: String(e) });
  }
}

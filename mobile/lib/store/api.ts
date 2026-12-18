import API from "@/lib/api";
import { fetchProfile } from "@/lib/profile";
import type { GridBundle } from "@/lib/store/catalog";

export async function purchaseStoreItem(itemId: string, price: number): Promise<void> {
  await API.post("/api/store/purchase-item", {
    item_id: itemId,
    price,
  });
  await fetchProfile();
}

/** Buy board + piece separately (web bundle parity). */
export async function purchaseGridBundle(bundle: GridBundle, owned: Set<string>): Promise<void> {
  if (!owned.has(bundle.boardId)) {
    await purchaseStoreItem(bundle.boardId, bundle.boardPrice);
  }
  const fresh = new Set(
    (await fetchProfile()).purchased_items ?? [],
  );
  if (!fresh.has(bundle.pieceId)) {
    await purchaseStoreItem(bundle.pieceId, bundle.piecePrice);
  }
  await fetchProfile();
}

export async function submitUpiPayment(
  utr: string,
  amount: number,
  packageId: string,
): Promise<void> {
  await API.post("/api/store/upi-submit", {
    utr: utr.trim(),
    amount,
    package_id: packageId,
    currency_type: "protocredits",
  });
}
